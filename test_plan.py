# python3 -m unittest test_plan    (no network; sync.yml runs it before plan.py)

import io
import runpy
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import plan

# What the release held on 2027-01-01, the day 24.03-LTS-SP5 was out.
THERE = {
    "26.09": ("x86_64", "aarch64"),
    "25.09": ("x86_64", "aarch64", "riscv64"),
    "24.03-LTS-SP4": ("x86_64", "aarch64", "loongarch64"),
    "22.03-LTS-SP4": ("x86_64", "aarch64"),
}


def assets(releases):
    names = [plan.image(r, a) for r, archs in releases.items() for a in archs]
    return names + [n + ".sha256sum" for n in names]


def site(releases, extra=()):
    """Upstream as {url: page}: release -> {arch: files in its directory}."""
    links = lambda names: "Index of /\n" + "".join('<a href="%s" title="x">x</a>\n' % n for n in names)
    pages = {plan.UPSTREAM: links(["openEuler-%s/" % r for r in releases] + list(extra))}
    for r, archs in releases.items():
        base = "%sopenEuler-%s/virtual_machine_img/" % (plan.UPSTREAM, r)
        if archs is None:
            continue
        pages[base] = links(["../"] + [a + "/" for a in archs])
        for a, files in archs.items():
            pages[base + a + "/"] = links(["../"] + files)
    return lambda url: pages.get(url, "")


def full(release, *archs):
    return {a: assets({release: (a,)}) for a in archs}


def upstream():
    return {r: full(r, *archs) for r, archs in THERE.items()}


class PlanTest(unittest.TestCase):
    def run_plan(self, releases, there=THERE, extra=()):
        names = assets(there) if isinstance(there, dict) else there
        with redirect_stderr(io.StringIO()) as log:
            todo = plan.plan(names, site(releases, extra))
        self.log = log.getvalue()
        return [(t["release"], t["arch"]) for t in todo]

    def test_nothing_new(self):
        self.assertEqual(self.run_plan(upstream()), [])

    def test_next_service_pack_of_a_line(self):
        sp5 = "24.03-LTS-SP5"
        up = dict(upstream(), **{sp5: full(sp5, "x86_64", "aarch64", "loongarch64")})
        self.assertEqual(self.run_plan(up), [(sp5, "aarch64"), (sp5, "loongarch64"), (sp5, "x86_64")])
        self.assertIn("24.03-LTS-SP5: upstream has aarch64, loongarch64, x86_64", self.log)

    def test_first_service_pack_of_a_line(self):
        there = dict(THERE, **{"28.03-LTS": ("x86_64",)})
        up = dict(upstream(), **{r: full(r, "x86_64") for r in ("28.03-LTS", "28.03-LTS-SP1")})
        self.assertEqual(self.run_plan(up, there), [("28.03-LTS-SP1", "x86_64")])

    def test_only_the_architecture_that_failed_is_done_again(self):
        sp5 = "24.03-LTS-SP5"
        there = dict(THERE, **{sp5: ("x86_64", "aarch64")})
        up = dict(upstream(), **{sp5: full(sp5, "x86_64", "aarch64", "loongarch64")})
        self.assertEqual(self.run_plan(up, there), [(sp5, "loongarch64")])

    def test_never_back_to_an_older_service_pack(self):
        up = upstream()
        del up["24.03-LTS-SP4"]
        up["24.03-LTS-SP3"] = full("24.03-LTS-SP3", "x86_64")
        self.assertEqual(self.run_plan(up), [])

    def test_service_packs_are_ordered_as_numbers(self):
        up = dict(upstream(), **{r: full(r, "x86_64") for r in ("24.03-LTS-SP10", "24.03-LTS-SP9")})
        self.assertEqual(self.run_plan(up), [("24.03-LTS-SP10", "x86_64")])

    def test_release_newer_than_everything(self):
        for new in ("27.03", "28.03-LTS"):
            up = dict(upstream(), **{new: full(new, "x86_64")})
            self.assertEqual(self.run_plan(up), [(new, "x86_64")])

    def test_older_line_stays_out(self):
        old = ("20.03-LTS-SP4", "22.09", "24.09", "25.03", "26.03-LTS")
        up = dict(upstream(), **{r: full(r, "x86_64") for r in old})
        self.assertEqual(self.run_plan(up), [])

    def test_other_products_stay_out(self):
        extra = ["openEuler-27.03-LTS-64kb/", "openEuler-Embedded-27.03/", "openEuler-preview/"]
        self.assertEqual(self.run_plan(upstream(), extra=extra), [])
        self.assertNotIn("27.03", self.log)

    def test_architecture_that_comes_later(self):
        up = dict(upstream(), **{"26.09": full("26.09", "x86_64", "aarch64", "riscv64")})
        self.assertEqual(self.run_plan(up), [("26.09", "riscv64")])

    def test_directory_without_an_image_yet(self):
        name = plan.image("27.03", "x86_64")
        for files in ([], [name], [name + ".sha256sum"]):
            up = dict(upstream(), **{"27.03": {"x86_64": files}})
            self.assertEqual(self.run_plan(up), [])
            self.assertIn("27.03: upstream has no image yet", self.log)

    def test_release_without_an_image_directory(self):
        self.assertEqual(self.run_plan(dict(upstream(), **{"27.03": None})), [])
        self.assertIn("27.03: upstream has no image yet", self.log)

    def test_half_uploaded_image(self):
        name = plan.image("26.09", "x86_64")
        for lost, todo in ((name, [("26.09", "x86_64")]), (name + ".sha256sum", [])):
            there = [n for n in assets(THERE) if n != lost]
            self.assertEqual(self.run_plan(upstream(), there), todo)

    def test_empty_release_or_changed_page_is_an_error(self):
        for there, up in (([], upstream()), (["other.txt"], upstream()), (THERE, {})):
            with self.assertRaises(SystemExit) as e:
                self.run_plan(up, there)
            self.assertIn("plan: no ", str(e.exception))


class FetchTest(unittest.TestCase):
    def fetch(self, answer):
        with mock.patch("urllib.request.urlopen", side_effect=[answer]) as u:
            try:
                return plan.fetch("https://x.test/")
            finally:
                self.request = u.call_args[0][0]

    def test_page(self):
        self.assertEqual(self.fetch(io.BytesIO(b"Index of /")), "Index of /")
        self.assertEqual(self.request.get_header("User-agent"), plan.USER_AGENT)

    def test_only_404_is_an_empty_page(self):
        error = lambda code: urllib.error.HTTPError("https://x.test/", code, "x", {}, io.BytesIO())
        self.assertEqual(self.fetch(error(404)), "")
        for e in (error(403), error(503), urllib.error.URLError("unreachable")):
            with self.assertRaises(urllib.error.URLError):
                self.fetch(e)

    def test_page_that_is_no_listing_is_an_error(self):
        for page in (b"", b"<html>Maintenance</html>"):
            with self.assertRaises(SystemExit):
                self.fetch(io.BytesIO(page))


class MainTest(unittest.TestCase):
    def output(self, releases):
        get, out = site(releases), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("\n".join(assets(THERE)) + "\n")), \
                redirect_stdout(out), redirect_stderr(io.StringIO()), \
                mock.patch("urllib.request.urlopen",
                           side_effect=lambda r, timeout: io.BytesIO(get(r.full_url).encode())):
            runpy.run_module("plan", run_name="__main__")
        return out.getvalue()

    def test_json_is_the_only_output(self):
        self.assertEqual(self.output(dict(upstream(), **{"27.03": full("27.03", "x86_64")})),
                         '[{"release": "27.03", "arch": "x86_64"}]\n')

    def test_nothing_to_do(self):
        # sync.yml compares with exactly this.
        self.assertEqual(self.output(upstream()), "[]\n")


if __name__ == "__main__":
    unittest.main()
