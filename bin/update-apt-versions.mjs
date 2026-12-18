#!/usr/bin/env node

// Update the pinned versions of apt packages in Dockerfiles.
//
// Packages are pinned (pkg=version) to avoid involuntary upgrades, but pins
// age: security updates change the candidate version of a package even when
// the base image does not change, and any base image bump invalidates them all.
//
// For every stage of a Dockerfile, this script asks the base image of that very
// stage which version `apt-get install <package>` would install, then rewrites
// the pin when it differs. Resolution runs once per distinct base image.
//
// Usage: ./bin/update-apt-versions.mjs [--help] [--dry-run | --check] [path...]
//
// Without path, every Dockerfile of bases/, services/ and the templates is
// processed. A path can be a Dockerfile or a directory containing one.

import { execFileSync } from "node:child_process";
import { globSync } from "node:fs";
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const DEFAULT_GLOBS = [
    "bases/*/Dockerfile",
    "template/Dockerfile",
    "template-async/Dockerfile",
    "services/*/Dockerfile",
];

// Shebang-free base image name, as accepted by `docker run`
const IMAGE_PATTERN = /^[a-z0-9][a-z0-9._\-/:@]*$/i;

const usage = (errorNumber = 0) => {
    const out = errorNumber === 0 ? console.log : console.error;
    out("Usage: ./bin/update-apt-versions.mjs [--help] [--dry-run | --check] [path...]");
    out("");
    out("Options:");
    out("  --dry-run  Show the pins that would be updated, write nothing");
    out("  --check    Write nothing, exit 1 when a pin is outdated, exit 2 when a");
    out("             pin cannot be resolved (for CI)");
    out("  --help     Show this help");
    out("");
    out("Without path, every Dockerfile of bases/, services/, template/ and");
    out("template-async/ is processed.");
    process.exit(errorNumber);
};

const parseArgs = () => {
    const options = { check: false, dryRun: false, paths: [] };
    for (const arg of process.argv.slice(2)) {
        switch (arg) {
            case "--help":
                usage(0);
                break;
            case "--dry-run":
                options.dryRun = true;
                break;
            case "--check":
                options.check = true;
                break;
            default:
                if (arg.startsWith("-")) {
                    console.error(`Unknown option: ${arg}`);
                    usage(1);
                }
                options.paths.push(arg);
        }
    }
    return options;
};

/**
 * Split a text into logical instructions (Dockerfile continuations joined).
 *
 * @param {string} text - Whole Dockerfile content.
 * @return {Array<{start: number, end: number}>} Offsets of each instruction in text.
 */
const splitInstructions = (text) => {
    const lines = [];
    let position = 0;
    while (position <= text.length) {
        const newline = text.indexOf("\n", position);
        const end = newline === -1 ? text.length : newline;
        lines.push({ start: position, end });
        if (newline === -1) {
            break;
        }
        position = newline + 1;
    }

    const instructions = [];
    let current = null;
    for (const line of lines) {
        const raw = text.slice(line.start, line.end);
        const trimmed = raw.trim();
        // Docker removes comment lines before joining continuations: they
        // neither start nor end an instruction.
        if (trimmed.startsWith("#")) {
            continue;
        }
        const continues = trimmed.endsWith("\\");
        if (current === null) {
            // Blank lines are never instruction starts
            if (trimmed === "") {
                continue;
            }
            current = { start: line.start, end: line.end };
        } else {
            current.end = line.end;
        }
        if (!continues) {
            instructions.push(current);
            current = null;
        }
    }
    if (current !== null) {
        instructions.push(current);
    }
    return instructions;
};

/**
 * Tokenize a span of text, skipping continuations and whitespace.
 *
 * Offsets are kept in the original text, so that a pin can be replaced in
 * place without reformatting the line it belongs to.
 *
 * @param {string} text - Whole Dockerfile content.
 * @param {number} start - Span start offset.
 * @param {number} end - Span end offset.
 * @return {Array<{value: string, start: number, end: number}>} Tokens.
 */
const tokenize = (text, start, end) => {
    const tokens = [];
    let index = start;
    // Docker strips a whole comment line before joining continuations, so a
    // `#` line must never contribute tokens (nor fake pins) to the command.
    let lineStart = true;
    while (index < end) {
        const char = text[index];
        if (char === "\\" && text[index + 1] === "\n") {
            index += 2;
            lineStart = true;
            continue;
        }
        if (char === "\\" && text[index + 1] === "\r" && text[index + 2] === "\n") {
            index += 3;
            lineStart = true;
            continue;
        }
        if (lineStart && char === "#") {
            while (index < end && text[index] !== "\n") {
                index += 1;
            }
            continue;
        }
        if (/\s/.test(char)) {
            if (char === "\n") {
                lineStart = true;
            }
            index += 1;
            continue;
        }
        lineStart = false;
        let cursor = index;
        let value = "";
        while (cursor < end) {
            const next = text[cursor];
            if (next === "\\" && (text[cursor + 1] === "\n" || (text[cursor + 1] === "\r" && text[cursor + 2] === "\n"))) {
                break;
            }
            if (/\s/.test(next)) {
                break;
            }
            value += next;
            cursor += 1;
        }
        tokens.push({ value, start: index, end: cursor });
        index = cursor;
    }
    return tokens;
};

/**
 * Extract the pins of every apt-get install command of a RUN instruction.
 *
 * @param {Array<{value: string, start: number, end: number}>} tokens - Tokens of the instruction.
 * @return {Array<{name: string, version: string, start: number, end: number}>} Pins.
 */
const extractPins = (tokens) => {
    const separators = new Set(["&&", "||", ";", "|", "&"]);
    const commands = [];
    let command = [];
    for (const token of tokens) {
        if (separators.has(token.value)) {
            commands.push(command);
            command = [];
        } else {
            command.push(token);
        }
    }
    commands.push(command);

    const pins = [];
    for (const words of commands) {
        const values = words.map((word) => word.value);
        const aptGet = values.findIndex((value) => value === "apt-get" || value.endsWith("/apt-get"));
        const install = values.indexOf("install");
        // `install` is matched as a whole word: --no-install-recommends is another token
        if (aptGet === -1 || install === -1 || install < aptGet) {
            continue;
        }
        for (let index = install + 1; index < words.length; index += 1) {
            const value = words[index].value;
            if (value.startsWith("-")) {
                continue;
            }
            const match = /^([a-z0-9][a-z0-9.+-]*)=([0-9][^\s]*)$/i.exec(value);
            if (match) {
                pins.push({
                    name: match[1],
                    version: match[2],
                    start: words[index].start,
                    end: words[index].end,
                });
            }
        }
    }
    return pins;
};

/**
 * Describe the stages of a Dockerfile and the pins they contain.
 *
 * @param {string} path - Path of the Dockerfile.
 * @return {{path: string, text: string, pins: Array<object>, skipped: Array<object>}} Analysis.
 */
const analyse = (path) => {
    const text = readFileSync(path, "utf8");
    const instructions = splitInstructions(text);
    const pins = [];
    const skipped = [];
    // Names introduced by `AS` in earlier stages; a `FROM <alias>` inherits a
    // local stage, its base image cannot be resolved by pulling the alias.
    const stageAliases = new Set();
    let image = null;

    for (const instruction of instructions) {
        const tokens = tokenize(text, instruction.start, instruction.end);
        if (tokens.length === 0) {
            continue;
        }
        const keyword = tokens[0].value.toUpperCase();

        if (keyword === "FROM") {
            const words = tokens.slice(1).map((token) => token.value);
            const candidate = words.find((word) => !word.startsWith("--"));
            const asIndex = words.findIndex((word) => word.toLowerCase() === "as");
            const alias = asIndex === -1 ? null : words[asIndex + 1];
            if (alias) {
                stageAliases.add(alias.toLowerCase());
            }
            image = !candidate
                || candidate.toLowerCase() === "scratch"
                || stageAliases.has(candidate.toLowerCase())
                ? null
                : candidate;
            continue;
        }

        if (keyword !== "RUN") {
            continue;
        }

        const found = extractPins(tokens);
        for (const pin of found) {
            const line = text.slice(0, pin.start).split("\n").length;
            if (image === null || !IMAGE_PATTERN.test(image)) {
                skipped.push({ ...pin, line, reason: `base image not resolvable: ${image ?? "none"}` });
                continue;
            }
            pins.push({ ...pin, image, line });
        }
    }

    return { path, text, pins, skipped };
};

/**
 * Ask a base image which version of each package apt-get install would pick.
 *
 * @param {string} image - Base image reference.
 * @param {Array<string>} names - Package names.
 * @return {Map<string, string>} Candidate version per package name (empty when unknown).
 */
const resolveCandidates = (image, names) => {
    const script = [
        "apt-get update -qq >/dev/null 2>&1",
        `for name in ${names.join(" ")}; do`,
        `  version="$(apt-cache policy "$name" 2>/dev/null | sed -n 's/^ *Candidate: //p')"`,
        `  printf '%s\\t%s\\n' "$name" "$version"`,
        "done",
    ].join("\n");

    const output = execFileSync("docker", ["run", "--rm", image, "sh", "-c", script], {
        encoding: "utf8",
        maxBuffer: 32 * 1024 * 1024,
        timeout: 30 * 60 * 1000,
        stdio: ["ignore", "pipe", "pipe"],
    });

    const candidates = new Map();
    for (const line of output.split("\n")) {
        const [name, version] = line.split("\t");
        if (name) {
            candidates.set(name, (version ?? "").trim());
        }
    }
    return candidates;
};

const main = () => {
    const options = parseArgs();
    const paths = options.paths.length > 0
        ? options.paths.map((path) => (path.endsWith("Dockerfile") ? path : `${path.replace(/\/$/, "")}/Dockerfile`))
        : DEFAULT_GLOBS.flatMap((pattern) => globSync(pattern));

    if (paths.length === 0) {
        console.error("No Dockerfile to process.");
        process.exit(1);
    }

    const analyses = paths.map(analyse);

    // One resolution per distinct base image
    const wanted = new Map();
    for (const analysis of analyses) {
        for (const pin of analysis.pins) {
            if (!wanted.has(pin.image)) {
                wanted.set(pin.image, new Set());
            }
            wanted.get(pin.image).add(pin.name);
        }
    }

    const candidates = new Map();
    for (const [image, names] of [...wanted].sort()) {
        console.log(`Resolving ${names.size} package(s) in ${image}`);
        try {
            candidates.set(image, resolveCandidates(image, [...names].sort()));
        } catch (error) {
            const stderr = String(error.stderr ?? "").trim().split("\n").filter(Boolean).pop();
            console.error(`  ${image}: ${stderr ?? error.message}`);
            candidates.set(image, new Map());
        }
    }

    console.log();

    let filesTouched = 0;
    let pinsUpdated = 0;
    let pinsUpToDate = 0;
    const unresolved = [];

    for (const analysis of analyses) {
        const changes = [];
        for (const pin of analysis.pins) {
            const candidate = candidates.get(pin.image)?.get(pin.name) ?? "";
            if (candidate === "" || candidate === "(none)") {
                unresolved.push({ path: analysis.path, line: pin.line, name: pin.name, version: pin.version, image: pin.image });
                continue;
            }
            if (candidate === pin.version) {
                pinsUpToDate += 1;
                continue;
            }
            changes.push({ ...pin, candidate });
        }
        for (const entry of analysis.skipped) {
            unresolved.push({ path: analysis.path, line: entry.line, name: entry.name, version: entry.version, image: entry.reason });
        }

        if (changes.length === 0) {
            continue;
        }
        filesTouched += 1;
        pinsUpdated += changes.length;
        for (const change of changes) {
            console.log(`${analysis.path}:${change.line}  ${change.name}  ${change.version} -> ${change.candidate}`);
        }

        if (options.dryRun || options.check) {
            continue;
        }
        let text = analysis.text;
        for (const change of [...changes].sort((a, b) => b.start - a.start)) {
            text = text.slice(0, change.start) + `${change.name}=${change.candidate}` + text.slice(change.end);
        }
        writeFileSync(analysis.path, text);
    }

    for (const entry of unresolved) {
        const version = entry.version === undefined ? "" : ` (pin ${entry.version})`;
        console.error(`unresolved: ${entry.path}:${entry.line}  ${entry.name}${version}  ${entry.image}`);
    }

    console.log();
    console.log(`${filesTouched} file(s), ${pinsUpdated} pin(s) to update, ${pinsUpToDate} up to date, ${unresolved.length} unresolved`);

    // 1: outdated pins, an error of the repository itself
    // 2: unresolved pins, which may only come from a registry or network failure
    if (options.check) {
        if (pinsUpdated > 0) {
            process.exit(1);
        }
        if (unresolved.length > 0) {
            process.exit(2);
        }
    }
};

// Run only when executed directly, so tests can import the helpers.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    main();
}

export { analyse, extractPins, splitInstructions, tokenize };
