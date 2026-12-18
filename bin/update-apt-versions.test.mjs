import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { analyse } from "./update-apt-versions.mjs";

const analyseText = (t, text) => {
    const directory = mkdtempSync(join(tmpdir(), "update-apt-versions-"));
    t.after(() => rmSync(directory, { recursive: true, force: true }));
    const path = join(directory, "Dockerfile");
    writeFileSync(path, text);
    return analyse(path);
};

const summary = (analysis) => analysis.pins.map((pin) => [pin.name, pin.version, pin.image]);

test("une ligne de commentaire dans une continuation est ignorée", (t) => {
    const analysis = analyseText(t, [
        "FROM debian:trixie",
        "RUN apt-get update && \\",
        "    # install dependencies",
        "    apt-get install -y git=1:2.47.3-0+deb13u1 && \\",
        "    apt-get clean",
        "",
    ].join("\n"));

    assert.deepEqual(summary(analysis), [["git", "1:2.47.3-0+deb13u1", "debian:trixie"]]);
    assert.deepEqual(analysis.skipped, []);
});

test("un pin apparent dans un commentaire n'est pas extrait", (t) => {
    const analysis = analyseText(t, [
        "FROM debian:trixie",
        "RUN apt-get update \\",
        "# install git=9.9",
        " && apt-get install -y git=1.0",
        "",
    ].join("\n"));

    assert.deepEqual(summary(analysis), [["git", "1.0", "debian:trixie"]]);
    const [pin] = analysis.pins;
    assert.equal(analysis.text.slice(pin.start, pin.end), "git=1.0");
});

test("une continuation CRLF commentée garde ses pins", (t) => {
    const analysis = analyseText(t, [
        "FROM debian:trixie\r",
        "RUN apt-get update && \\\r",
        "# install\r",
        "    apt-get install -y git=1.0\r",
        "",
    ].join("\n"));

    assert.deepEqual(summary(analysis), [["git", "1.0", "debian:trixie"]]);
});

test("deux stages sur la même image de base résolvent tous leurs pins", (t) => {
    const analysis = analyseText(t, [
        "FROM debian:trixie AS build",
        "RUN apt-get install -y git=1",
        "FROM debian:trixie",
        "RUN apt-get install -y curl=2",
        "",
    ].join("\n"));

    assert.deepEqual(summary(analysis), [
        ["git", "1", "debian:trixie"],
        ["curl", "2", "debian:trixie"],
    ]);
    assert.deepEqual(analysis.skipped, []);
});

test("un stage construit depuis un alias n'est pas résolu comme une image", (t) => {
    const analysis = analyseText(t, [
        "FROM debian:trixie AS Builder",
        "RUN apt-get install -y git=1",
        "FROM builder",
        "RUN apt-get install -y curl=2",
        "",
    ].join("\n"));

    assert.deepEqual(summary(analysis), [["git", "1", "debian:trixie"]]);
    assert.equal(analysis.skipped.length, 1);
    assert.equal(analysis.skipped[0].name, "curl");
    assert.match(analysis.skipped[0].reason, /base image not resolvable/);
});

test("chaque stage résout ses pins dans sa propre image de base", (t) => {
    const analysis = analyseText(t, [
        "FROM debian:bookworm AS dvc-files",
        "RUN apt-get install -y git=1",
        "FROM debian:trixie",
        "RUN apt-get install -y git=2",
        "",
    ].join("\n"));

    assert.deepEqual(summary(analysis), [
        ["git", "1", "debian:bookworm"],
        ["git", "2", "debian:trixie"],
    ]);
});

test("chaque pin est rapporté à sa propre ligne dans une instruction multi-lignes", (t) => {
    const analysis = analyseText(t, [
        "FROM debian:trixie",
        "RUN apt-get update && \\",
        "    apt-get install -y \\",
        "      git=1.0 \\",
        "      curl=2",
        "",
    ].join("\n"));

    assert.deepEqual(
        analysis.pins.map((pin) => [pin.name, pin.line]),
        [["git", 4], ["curl", 5]],
    );
});

test("un pin hors de tout stage n'est signalé qu'une fois", (t) => {
    const analysis = analyseText(t, [
        "RUN apt-get install -y git=1",
        "FROM debian:trixie",
        "",
    ].join("\n"));

    assert.deepEqual(analysis.pins, []);
    assert.equal(analysis.skipped.length, 1);
    assert.equal(analysis.skipped[0].name, "git");
    assert.match(analysis.skipped[0].reason, /base image not resolvable/);
});
