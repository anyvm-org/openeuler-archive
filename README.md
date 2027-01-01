# openeuler-archive

Re-hosted **openEuler virtual-machine images** for the
[anyvm-org](https://github.com/anyvm-org) image builders.

## Why this repo exists

`openeuler-builder` starts every build by downloading an ~940 MB
`.qcow2.xz` VM image. Getting those bytes onto a GitHub Actions runner has
been the single most expensive step of the build, and no upstream source
solves it:

| Source | Throughput on the CI runner | Time for the 938 MB image |
|--------|------------------------------|---------------------------|
| `repo.openeuler.org` (origin) | 1.14 MB/s | 13m43s |
| `mirrors.aliyun.com` (mirror) | 4.08 MB/s, but unstable | 3m50s in a good run, still going at 19m in a bad one |
| release asset of this repo | runner and asset are in the same cloud | seconds |

The origin is **server-side rate limited**, not far away: it delivers the
same ~1.2 MB/s to a Hong Kong VPS a few hundred kilometres from it as it
does to a US runner, so picking a geographically closer mirror does not
help. `mirrors.aliyun.com` is the only mirror with an overseas CDN edge
(a US client resolves it to a node in Atlanta) and it did cut the download
to 3m50s, but its throughput varies a lot between runs.

Hosting the images as GitHub release assets removes the variable entirely:
the runner and the asset live in the same cloud.

This is the same approach as
[netbsd-archive](https://github.com/anyvm-org/netbsd-archive), which
re-hosts NetBSD images that `archive.netbsd.org` refuses to serve to CI
ranges.

## What is hosted here

Byte-for-byte, **unmodified** copies of the official openEuler VM images
published under
`https://repo.openeuler.org/openEuler-<release>/virtual_machine_img/<arch>/`.
Nothing is repackaged or patched -- this is a download-reliability mirror,
not a fork.

Each image is uploaded together with its upstream `.sha256sum`, and the
sync job verifies the digest before uploading, so an asset here either
matches upstream exactly or never gets published.

Asset names keep the upstream filename, including the `.qcow2.xz` suffix,
so the builder picks the right decompress path:
`openEuler-<release>-<arch>.qcow2.xz`.

See the [releases](../../releases) page for what is there.

## How the builders use it

Point the builder conf's image link at a release asset here:

```sh
VM_VHD_LINK="https://github.com/anyvm-org/openeuler-archive/releases/download/<tag>/openEuler-25.09-x86_64.qcow2.xz"
```

Note that this only covers the IMAGE download. The guest's own `dnf` still
talks to upstream at build time; `openeuler-builder`'s
`hooks/vm_postBuild.sh` keeps it on `repo.openeuler.org` (the file says
why a faster mirror was tried and dropped).

## How a new openEuler release gets here

By itself. `openeuler-builder` starts the **Sync upstream images** workflow
once a day (its `.github/workflows/archive.yml`), and `plan.py` compares
upstream with the release here. Mirrored is, for every architecture upstream
has an image for:

- the newest release of each line that is here already (with 24.03-LTS-SP4
  here, 24.03-LTS-SP5 is next), and
- a release newer than everything here.

Published images are immutable, so an image that is here is never fetched
again. To start a sync by hand, run the workflow (`workflow_dispatch`). An
older line that is not here (20.03-LTS, 24.09, ...) is not picked up: upload
one of its images with its `.sha256sum` by hand, and the line is followed
from then on.

The sync runs about 12 hours before `openeuler-builder`'s upstream watcher.
The watcher derives a new release's confs from the previous release's by
swapping the version inside the asset NAME; the tag in the URL is copied
unchanged, so everything stays under `v1.0.0`. When an image is not here the
watcher fails its URL check (HTTP 404): look at the last sync run then. It
also fails when upstream drops an arch the previous release had (26.09 has no
riscv64); land those confs by hand.

## License / provenance

These are unmodified openEuler distribution images. openEuler is released
under the [Mulan PSL v2](http://license.coscl.org.cn/MulanPSL2); the
original copyright and distribution terms apply unchanged. This repository
only re-hosts the bytes for download reliability on CI.
