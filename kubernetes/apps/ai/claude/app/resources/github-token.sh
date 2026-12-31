#!/bin/bash
# Keeps a GitHub token of one hour in /github/token. Runs next to Claude and is the
# only container with the private key of the GitHub App. The token opens only
# home-ops, also when the App is installed on more repositories
set -uo pipefail
umask 077

api=https://api.github.com

b64() { base64 -w0 | tr '+/' '-_' | tr -d '='; }

# field <name>: that field of the JSON object on stdin. Never prints the JSON itself,
# which can hold a token
field() {
    perl -MJSON::PP -0777 -e '
        my $json = eval { decode_json(<STDIN>) };
        my $value = ref $json eq "HASH" ? $json->{$ARGV[0]} : undef;
        die "No $ARGV[0] in the answer of GitHub\n" unless defined $value && length $value;
        print $value;
    ' "$1"
}

# call <bearer> <curl arguments>; the bearer stays off the command line
call() {
    local bearer=$1
    shift
    curl -fsS --max-time 20 -H @- -H 'Accept: application/vnd.github+json' "$@" <<<"Authorization: Bearer $bearer"
}

new_token() {
    local now unsigned signature jwt id
    now=$(date +%s)
    unsigned=$(printf '{"alg":"RS256","typ":"JWT"}' | b64).$(printf '{"iss":"%s","iat":%d,"exp":%d}' "$GITHUB_APP_CLIENT_ID" $((now - 60)) $((now + 540)) | b64)
    signature=$(printf %s "$unsigned" | openssl dgst -sha256 -sign /secrets/github/key.pem -binary | b64) || return 1
    jwt=$unsigned.$signature
    id=$(call "$jwt" "$api/repos/$GITHUB_REPOSITORY/installation" | field id) || return 1
    call "$jwt" -X POST "$api/app/installations/$id/access_tokens" \
        -d "{\"repositories\":[\"${GITHUB_REPOSITORY#*/}\"]}" | field token
}

trap 'exit 0' TERM INT
while true; do
    if new_token >/github/token.new && [ -s /github/token.new ]; then
        mv /github/token.new /github/token
        echo "New token"
        sleep 2700 &
    else
        echo "No new token, trying again in a minute"
        sleep 60 &
    fi
    wait
done
