#!/usr/bin/env python3
# Print the images sync.yml has to mirror now, as a JSON list of
# {"release", "arch"}. stdin: the names of the assets that are on the
# release already, one per line. What was looked at goes to stderr.
#
# Mirrored is, for every architecture upstream has an image for:
#   - the newest release of each line that is on the release already
#     (24.03-LTS-SP4 there and SP5 upstream -> SP5), and
#   - a release newer than everything there (26.09 there -> 27.03).
# An older line nobody asked for (20.03-LTS, 24.09) stays out. This is the
# rule base-builder's watch.py has for the releases openeuler-builder builds.
#
# An image that is there is never fetched again: the published images are
# immutable, and replacing an asset deletes the live one first, so a builder
# downloading it at that moment would get a 404. sync.yml uploads the
# checksum file first, so an image that is there is complete.

import json
import re
import sys
import urllib.error
import urllib.request

UPSTREAM = "https://repo.openeuler.org/"
USER_AGENT = "anyvm-org/openeuler-archive (+https://github.com/anyvm-org/openeuler-archive)"

# Anchored, so that openEuler-22.03-LTS-64kb/, openEuler-Embedded-26.03/ and
# openEuler-preview/ do not match.
VERSION = r"\d{2}\.\d{2}(?:-LTS(?:-SP\d+)?)?"
RELEASE_DIR = re.compile(r'href="openEuler-(%s)/"' % VERSION)
ARCH_DIR = re.compile(r'href="([a-z0-9_]+)/"')
ASSET = re.compile(r"openEuler-(%s)-([a-z0-9_]+)\.qcow2\.xz" % VERSION)


def fetch(url):
    """The page, or "" when it does not exist. Any other failure raises."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            page = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ""
        raise
    if "Index of" not in page:
        sys.exit("plan: %s is not a directory listing" % url)
    return page


def order(release):
    return [int(n) for n in re.findall(r"\d+", release)]


def line(release):
    return release.split("-SP")[0]


def newest(releases):
    """{line: its newest release}"""
    return {line(r): r for r in sorted(releases, key=order)}


def image(release, arch):
    return "openEuler-%s-%s.qcow2.xz" % (release, arch)


def plan(assets, get=fetch):
    assets = set(assets)
    there = {m.group(1) for m in map(ASSET.fullmatch, assets) if m}
    if not there:
        sys.exit("plan: no image on the release, so no line to follow")
    upstream = set(RELEASE_DIR.findall(get(UPSTREAM)))
    if not upstream:
        sys.exit("plan: no release found on %s, has the page changed?" % UPSTREAM)

    have = newest(there)
    top = max(there, key=order)
    todo = []
    for release in newest(upstream).values():
        if order(release) < order(have.get(line(release), top)):
            continue
        images = "%sopenEuler-%s/virtual_machine_img/" % (UPSTREAM, release)
        found = []
        for arch in sorted(set(ARCH_DIR.findall(get(images)))):
            name = image(release, arch)
            page = get(images + arch + "/")
            # Upstream creates the directory first (26.09/riscv64 is empty).
            if all('href="%s"' % n in page for n in (name, name + ".sha256sum")):
                found.append(arch)
                if name not in assets:
                    todo.append({"release": release, "arch": arch})
        print("%s: upstream has %s" % (release, ", ".join(found) or "no image yet"),
              file=sys.stderr)
    return todo


if __name__ == "__main__":
    print(json.dumps(plan(sys.stdin.read().split())))
