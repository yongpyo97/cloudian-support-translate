"""Remove superseded Cloudian registry objects after both release images pass CI."""

import json
import os
import re
import subprocess


DIGEST = re.compile(r"^sha256:[a-f0-9]{64}$")
RELEASE_TAG = re.compile(r"^linux-v([0-9]+(?:\.[0-9]+){2,3})$")
REGISTRY = "ghcr.io/yongpyo97/cloudian-support-translate"
PACKAGE_VERSIONS = "/users/yongpyo97/packages/container/cloudian-support-translate/versions"


def gh_versions():
    pages = subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", PACKAGE_VERSIONS + "?per_page=100"], text=True,
    )
    return [version for page in json.loads(pages) for version in page]


def tags(version):
    return set(version.get("metadata", {}).get("container", {}).get("tags", []))


def release_number(tag):
    match = RELEASE_TAG.fullmatch(tag)
    return tuple(map(int, match[1].split("."))) if match else ()


def retired_tag(tag, previous):
    version = release_number(tag)
    return bool(version) and version < previous


def protect_manifests(roots, inspect):
    protected = set()
    remaining = list(roots)
    while remaining:
        digest = remaining.pop()
        if digest in protected:
            continue
        assert DIGEST.fullmatch(digest), "Unexpected registry digest."
        protected.add(digest)
        payload = inspect(digest)
        remaining.extend(manifest["digest"] for manifest in payload.get("manifests", []))
    return protected


def inspect(digest):
    result = subprocess.check_output(
        ["docker", "buildx", "imagetools", "inspect", "--raw", f"{REGISTRY}@{digest}"], text=True,
    )
    return json.loads(result)


def prune():
    assert os.environ["IMAGE"] == REGISTRY
    expected = {
        os.environ["CURRENT_VERSION"]: os.environ["CURRENT_DIGEST"],
        os.environ["PREVIOUS_VERSION"]: os.environ["PREVIOUS_DIGEST"],
        "linux-preview": os.environ["CURRENT_DIGEST"],
    }
    assert len(set(expected.values())) == 2
    versions = gh_versions()
    versions_by_tag = {tag: version["name"] for version in versions for tag in tags(version)}
    assert all(versions_by_tag.get(tag) == digest for tag, digest in expected.items()), "Release tag verification failed."
    previous = release_number(os.environ["PREVIOUS_VERSION"])
    assert previous and release_number(os.environ["CURRENT_VERSION"]) > previous
    roots = {digest for tag, digest in versions_by_tag.items() if not retired_tag(tag, previous)}
    protected = protect_manifests(roots, inspect)
    candidates = [version for version in versions if version["name"] not in protected
                  and all(retired_tag(tag, previous) for tag in tags(version))]
    assert all(DIGEST.fullmatch(version["name"]) and type(version["id"]) is int for version in candidates)
    # Check a fresh listing before deletion to catch newly tagged versions.
    latest = gh_versions()
    latest_tagged = {tag: version["name"] for version in latest for tag in tags(version)}
    assert latest_tagged == versions_by_tag, "Tags changed during cleanup."
    latest_versions = {version["id"]: version["name"] for version in latest}
    for version in candidates:
        if latest_versions.get(version["id"]) != version["name"]:
            continue
        print("Removing superseded registry digest", version["name"], flush=True)
        subprocess.run(["gh", "api", "--method", "DELETE",
                        PACKAGE_VERSIONS + "/" + str(version["id"])], check=True)
    result = gh_versions()
    result_tags = {tag: version["name"] for version in result for tag in tags(version)}
    assert all(result_tags.get(tag) == digest for tag, digest in expected.items())
    print("Both Cloudian releases and their architecture manifests are retained.")


if __name__ == "__main__":
    prune()
