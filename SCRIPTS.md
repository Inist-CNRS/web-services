# Scripts

Available scripts:

- generate:example-metadata
- generate:example-tests
- generate:service
- help
- insert:description
- insert:swagger:description
- publish
- update:apt
- update:images
- test:local
- test:remote
- test:remotes

## generate:example-metadata

Usage: `npm run generate:example-metadata services/service-name exampleName|exampleIndex`

Output dot notation metadata for the example (`exampleName` in
`services/service-name/examples.http`), so that you copy it in the `.ini`
matching the query.

## generate:example-tests

Usage: `npm run generate:example-tests services/service-name`

Required: `services/service-name/examples.http` must exist

Create  `services/service-name/tests.hurl`

which can be used to test the service, locally, as well as remotely.

## generate:service

Usage: `npm run generate:service service-name`

Scaffold the `services/service-name` directory, and customize all required
files.

Example:

```bash
$ npm run generate:service first-test
Creating service first-test from template

Short description: Premier test
Long description : Pas vraiment le premier en fait.
Author name : François Parmentier
Author email: francois.parmentier@gmail.com
```

## generate:service-async

Usage: `npm run generate:service-async servicename`

Scaffold the `services/data-servicename` directory, and customize all required
files for an asynchronous service.

Example:

```bash
$ npm run generate:service-async secondtest
Creating service data-secondtest from template

Short description: Deuxième test
Long description : Pas vraiment le premier en fait.
Author name : François Parmentier
Author email: francois.parmentier@gmail.com
```

## help

Usage: `npm run help`

Display this help (file `SCRIPT.md`).

Help is colorized if you have `bat` installed.

See <https://github.com/sharkdp/bat>.

## insert:description

Usage: `npm run insert:description services/service-name/v1_path.md`

Insert the Markdown description of a route into the matching `.ini` metadata
(`post.description`).  
Convert multiline markdown into one-line metadata (using `^M` character).
Replace the `_` character in the markdown files names with `/`, to match the path of the `.ini`s to be modified.

Example:

```bash
$ npm run insert:description services/terms-extraction/v*.md

> web-services@1.0.0 insert:description
> ./bin/insert-description.sh services/terms-extraction/v1_teeft_en.md services/terms-extraction/v1_teeft_fr.md services/terms-extraction/v1_teeft_with-numbers_en.md services/terms-extraction/v1_teeft_with-numbers_fr.md

 - services/terms-extraction/v1/teeft/en.ini ✓
 - services/terms-extraction/v1/teeft/fr.ini ✓
 - services/terms-extraction/v1/teeft/with-numbers/en.ini ✓
 - services/terms-extraction/v1/teeft/with-numbers/fr.ini ✓
```

## insert:swagger:description

Usage: `npm run insert:swagger:description services/service-name`

Insert the Markdown content of `services/service-name/swagger.md` into
`services/service-name/swagger.json` as `info.description`.

Convert multiline markdown into one JSON string.  
Replace carriage return with `\n` and `"` with `\"`.

Example:

```bash
npm run insert:swagger:description services/data-termsuite
```

## publish

Usage: `npm run publish`

Required: credentials for daf's production machine.

Publish all services:

- to Inist's reverse proxy (at `service-name.services.istex.fr`)
- to its OpenAPI's documentation (<https://openapi.services.istex.fr>)
- to its [Prometheus](https://prometheus.io/)

All services with a `swagger.json` containing an enabled `servers.url` (with a
`standard` value for `x-profil`) are published.

## update:apt

Usage `npm run update:apt -- [--help | [--dry-run | --check] [path...]]`

Required: nothing. Without `path`, every `Dockerfile` of `bases/`, `services/`,
`template/` and `template-async/` is processed. A `path` is a `Dockerfile` or a
directory containing one.

Update the apt packages pinned in a `Dockerfile` (see
[CONTRIBUTING.md](CONTRIBUTING.md)), so that each pin matches the version
`apt-get install package` would install in the base image of the stage it
belongs to.

Pins age on their own: a security update changes the candidate version of a
package even when the base image does not change, and any base image bump
invalidates all of them.

Each pin is resolved inside the base image of **its own stage**, so a
multi-stage `Dockerfile` (a `dvc-files` stage on python, the service stage on
`ezs-python-server`) is handled correctly. One container is started per
distinct base image, so the first run pulls images and is slow.

The script is idempotent: a pin is rewritten only when the candidate version
differs.

> **Note**: a pin whose package has no candidate version in the current
> repository (a package removed from the distribution) is reported as
> `unresolved` and left untouched, so that you can pick a replacement.

### Parameters

- `--dry-run`: show the pins that would be updated, write nothing.
- `--check`: write nothing, exit with `1` when a pin is outdated, with `2` when
  a pin cannot be resolved. Both workflows run it, through
  [`bin/check-apt-pins.sh`](./bin/check-apt-pins.sh), before building an image.
- `--help`: show the usage of the command.

### Example

```shell
$ npm run update:apt -- --dry-run services/address-kit
services/address-kit/Dockerfile:5  git  1:2.47.3-0+deb13u1 -> 1:2.47.3-0+deb13u4

1 file(s), 1 pin(s) to update, 0 up to date, 0 unresolved
```

## update:images

Usage `npm run update:images -- [--help | [--dry-run] <[bases/]image-name>]`

Required: `image-name` should be a base image name, or a path to a base image
(`bases/image-name`).

Update all `Dockerfile`s directly depending from a base image.  
Update the template too, when it is the image used.  

> **Note**: when a base image depends from the given image, it will be updated,
> but no service depending from the latter will be updated, you have to run the
> script again, using the name of the latter image.

> **Reminder**: don't forget to build and push the base image before using this
> script.

### Parameters

- `--dry-run`: allow you to test your parameters, and will not execute any
  command, only show you what commands would be executed.
- `--help`: show the usage of the command

> **Note**: you only need `-- ` after script name when you use an option
> (beginning with `--`)

### Examples

```bash
$ npm run update:images -- --dry-run bases/ezs-python-server

> web-services@1.0.0 update:images
> ./bin/update-images.sh --dry-run bases/ezs-python-server

Update images depending from ezs-python-server (level )

Tag of the image: py3.9-no16-1.0.7

Directly depending images:
 - bases/ezs-python-saxon-server/Dockerfile
 - services/base-line/Dockerfile
 - services/base-line-python/Dockerfile
 - services/terms-extraction/Dockerfile
 - template/Dockerfile

Updating images:

 - bases/ezs-python-saxon-server/Dockerfile
sed -i -e "s/cnrsinist\/ezs-python-server:.*$/cnrsinist\/ezs-python-server:py3.9-no16-1.0.7/g" "bases/ezs-python-saxon-server/Dockerfile"
npm -w "bases/ezs-python-saxon-server" version patch
npm -w "bases/ezs-python-saxon-server" run build
npm -w "bases/ezs-python-saxon-server" run publish

***** Don't forget to run "updateBase bases/ezs-python-saxon-server" *******

 - services/base-line/Dockerfile
sed -i -e "s/cnrsinist\/ezs-python-server:.*$/cnrsinist\/ezs-python-server:py3.9-no16-1.0.7/g" "services/base-line/Dockerfile"
npm -w "services/base-line" version patch

 - services/base-line-python/Dockerfile
sed -i -e "s/cnrsinist\/ezs-python-server:.*$/cnrsinist\/ezs-python-server:py3.9-no16-1.0.7/g" "services/base-line-python/Dockerfile"
npm -w "services/base-line-python" version patch

 - services/terms-extraction/Dockerfile
sed -i -e "s/cnrsinist\/ezs-python-server:.*$/cnrsinist\/ezs-python-server:py3.9-no16-1.0.7/g" "services/terms-extraction/Dockerfile"
npm -w "services/terms-extraction" version patch

 - template/Dockerfile
sed -i -e "s/cnrsinist\/ezs-python-server:.*$/cnrsinist\/ezs-python-server:py3.9-no16-1.0.7/g" "template/Dockerfile"
git add template
git commit -m "Update template to ezs-python-server:py3.9-no16-1.0.7"
git push
```

```bash
$ npm run update:images -- --help

> web-services@1.0.0 update:images
> ./bin/update-images.sh --help

Usage: ./bin/update-images.sh [--help | [--dry-run] <[bases/]image-name>]
```

## test:local

Usage: `npm run test:local service-name`

Launch the tests from `services/service-name/tests.hurl` to
<http://localhost:31976>. The service has to be running.

## test:remote

Usage: `npm run test:remote service-name`

Launch the tests from `services/service-name/tests.hurl` to
<https://service-name.services.istex.fr>. The service has to be running.

## test:remotes

Usage: `npm run test:remotes [services/service-name]...`

Launch several services tests from `services/service-name/tests.hurl` to
<https://service-name.services.istex.fr>. The service has to be running.

Contrary to `test:remote`, it can launch the tests for several services in
production.

Without argument, it tests all services.

With path(s) to service(s), it will only test the selected services.

Examples:

```bash
npm run test:remotes services/* # Test all services
npm run test:remotes services/base-line services/terms-extraction # Test only 2 services
```
