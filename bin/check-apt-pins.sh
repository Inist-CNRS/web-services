#!/usr/bin/env bash

# Check the apt packages pinned in the Dockerfile of a service, before its
# image is built.
#
# apt-get refuses a pin whose version is no longer served by the repository,
# but only once the image has been pulled and rebuilt: the same failure, ten
# minutes later, with a message that says nothing about pins.
#
# Usage: ./bin/check-apt-pins.sh <branch-name|tag>
#
# The service is deduced from the reference, as the workflows pass it:
# - branch: services/<service-name>/<comment>
# - tag:    ws-<service-name>@<version>

set -uo pipefail

if [[ $# -ne 1 ]]; then
    echo "Usage: ./bin/check-apt-pins.sh <branch-name|tag>" >&2
    exit 64
fi

REF_NAME=$1

if [[ "$REF_NAME" == ws-* ]]; then
    SERVICE_INTERMEDIATE=${REF_NAME#ws-} # remove ws- part
    SERVICE_NAME=${SERVICE_INTERMEDIATE%@*} # remove version part
else
    SERVICE_INTERMEDIATE=${REF_NAME#services/} # remove services/ part
    SERVICE_NAME=${SERVICE_INTERMEDIATE%/*} # remove comment part
fi

DOCKERFILE="services/$SERVICE_NAME/Dockerfile"

if [[ ! -f "$DOCKERFILE" ]]; then
    echo "No $DOCKERFILE: nothing to check."
    exit 0
fi

echo "Checking pinned apt versions of $DOCKERFILE"
node bin/update-apt-versions.mjs --check "$DOCKERFILE"
STATUS=$?

case $STATUS in
    0)
        echo "Pinned apt versions are up to date."
        ;;
    1)
        echo "::error file=$DOCKERFILE::Pinned apt versions are outdated, the image cannot be built. Run 'npm run update:apt $DOCKERFILE', then commit the result."
        exit 1
        ;;
    *)
        # A pin that cannot be resolved does not prove it is wrong: the image
        # may be missing from the registry, or the network may be down. The
        # build is the authority, so this is not a failure.
        echo "::warning file=$DOCKERFILE::Could not resolve some apt pins, the build will tell."
        exit 0
        ;;
esac
