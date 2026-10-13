r"""Fetch the missing CA intermediates for the two sites that send an incomplete chain.

WHY this exists: `immigration.gov.np` and `election.gov.np` serve a valid leaf certificate but omit
the intermediate that links it to a public root, so verification fails. The fix recorded in
docs/crawl-targets.md rule 8 is to SUPPLY the missing intermediate -- never to disable verification.
An unverified chain would let anyone on the network path serve us forged government pages that Saral
would then cite to a citizen as official.

The intermediate's download URL is not guessed: it is read from the leaf's own Authority Information
Access extension ("CA Issuers"), published by the CA. We then PROVE the result before saving it: the
intermediate must actually have signed the leaf, and the pair must verify against certifi's roots.
Nothing is trusted because of where it was downloaded from.

The .pem files are gitignored (.gitignore has a blanket `*.pem`, a deliberate guard against ever
committing a private key), so this script is how they are recreated on a fresh clone.

Run: .venv\Scripts\python.exe scripts/fetch_intermediates.py
"""

from __future__ import annotations

import pathlib
import re
import socket
import ssl
import subprocess
import sys
import urllib.request

import certifi

HOSTS = ("immigration.gov.np", "election.gov.np")
CERTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "crawler" / "certs"


def openssl(args: list[str], stdin: str | bytes | None = None) -> subprocess.CompletedProcess:
    """Run openssl. A non-zero exit is information we read, never a reason to raise, so
    check=False is deliberate. Text mode replaces undecodable bytes because openssl's own
    messages are not UTF-8 on a Windows console."""
    if isinstance(stdin, bytes):
        return subprocess.run(["openssl", *args], input=stdin, capture_output=True, check=False)
    return subprocess.run(
        ["openssl", *args],
        input=stdin,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )


def write_pem(path: pathlib.Path, pem: str) -> None:
    r"""Write PEM with exactly one LF per line.

    openssl emits CRLF on Windows, and a text-mode write then expands each LF again, producing
    "\r\r\n". openssl still reads that happily, but Python's ssl PEM parser refuses the whole
    bundle -- so a certificate saved that way fails silently at crawl time. That is exactly how the
    first version of this script broke: the file looked fine and the crawl reported an outage.
    """
    lines = [line.rstrip("\r") for line in pem.replace("\r\n", "\n").split("\n")]
    body = "\n".join(line for line in lines if line.strip()) + "\n"
    path.write_text(body, encoding="ascii", newline="")


def leaf_pem(host: str) -> str:
    """The server's leaf certificate. Verification is off ONLY to read it; we ingest no content."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with (
        socket.create_connection((host, 443), timeout=20) as sock,
        ctx.wrap_socket(sock, server_hostname=host) as tls,
    ):
        return ssl.DER_cert_to_PEM_cert(tls.getpeercert(binary_form=True))


def ca_issuer_url(pem: str) -> str:
    """The intermediate's URL, read from the leaf's AIA extension. Published by the CA, not guessed."""
    out = openssl(["x509", "-noout", "-ext", "authorityInfoAccess"], pem).stdout
    found = re.search(r"CA Issuers - URI:(\S+)", out)
    if not found:
        raise SystemExit("no CA Issuers URI in the leaf's AIA extension; cannot proceed")
    return found.group(1)


def to_pem(raw: bytes) -> str:
    """CAs serve DER (.cer/.crt) or PEM; normalise to PEM text."""
    if b"-----BEGIN CERTIFICATE-----" in raw:
        return raw.decode("ascii")
    done = openssl(["x509", "-inform", "DER", "-outform", "PEM"], raw)
    if done.returncode != 0:
        raise SystemExit(f"could not parse the downloaded certificate: {done.stderr[:200]!r}")
    return done.stdout.decode("ascii")


def _with_temp_pem(name: str, pem: str, args: list[str], leaf: str) -> bool:
    tmp = CERTS_DIR / name
    write_pem(tmp, pem)
    try:
        return openssl([*args, str(tmp)] if args[-1] != "--" else args, leaf).returncode == 0
    finally:
        tmp.unlink(missing_ok=True)


def signed_the_leaf(intermediate: str, leaf: str) -> bool:
    """Prove this intermediate really issued that leaf, rather than trusting the download."""
    tmp = CERTS_DIR / "_verify_tmp.pem"
    write_pem(tmp, intermediate)
    try:
        # -partial_chain: treat the intermediate as the anchor for this one check.
        return openssl(["verify", "-partial_chain", "-trusted", str(tmp)], leaf).returncode == 0
    finally:
        tmp.unlink(missing_ok=True)


def chains_to_a_public_root(intermediate: str, leaf: str) -> bool:
    """The whole point: leaf + intermediate must verify against certifi's real roots."""
    tmp = CERTS_DIR / "_chain_tmp.pem"
    write_pem(tmp, intermediate)
    try:
        return (
            openssl(
                ["verify", "-CAfile", certifi.where(), "-untrusted", str(tmp)], leaf
            ).returncode
            == 0
        )
    finally:
        tmp.unlink(missing_ok=True)


def python_ssl_accepts(host: str, bundle_path: pathlib.Path) -> bool:
    """The check the first version lacked: Scrapy verifies through Python's ssl, which is stricter
    about PEM formatting than openssl is. Prove a real verified handshake before declaring success."""
    ctx = ssl.create_default_context(cafile=str(bundle_path))
    try:
        with (
            socket.create_connection((host, 443), timeout=20) as sock,
            ctx.wrap_socket(sock, server_hostname=host),
        ):
            return True
    except Exception:  # noqa: BLE001 - any failure means "do not claim this works"
        return False


def main() -> int:
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    failures = 0
    for host in HOSTS:
        print(f"=== {host}")
        try:
            leaf = leaf_pem(host)
            url = ca_issuer_url(leaf)
            print(f"  AIA CA Issuers: {url}")
            # The URL comes from the leaf's own AIA extension, and the result is verified below.
            with urllib.request.urlopen(url, timeout=30) as response:
                raw = response.read()
            intermediate = to_pem(raw)

            subject = openssl(["x509", "-noout", "-subject"], intermediate).stdout.strip()
            fingerprint = openssl(
                ["x509", "-noout", "-fingerprint", "-sha256"], intermediate
            ).stdout.strip()
            print(f"  {subject}")
            print(f"  {fingerprint}")

            if "PRIVATE KEY" in intermediate:
                print("  REFUSED: the download contains a private key")
                failures += 1
                continue
            if not signed_the_leaf(intermediate, leaf):
                print("  REFUSED: this certificate did not sign the site's leaf")
                failures += 1
                continue
            if not chains_to_a_public_root(intermediate, leaf):
                print("  REFUSED: leaf + intermediate do not verify against certifi's roots")
                failures += 1
                continue

            out = CERTS_DIR / f"{host}.pem"
            write_pem(out, intermediate)

            # Final gate: a real verified handshake through Python's ssl, using roots + this file.
            combined = CERTS_DIR / "_bundle_tmp.pem"
            roots = pathlib.Path(certifi.where()).read_text(encoding="ascii")
            write_pem(combined, roots + "\n" + intermediate)
            ok = python_ssl_accepts(host, combined)
            combined.unlink(missing_ok=True)
            if not ok:
                print("  REFUSED: Python's ssl would not complete a verified handshake")
                out.unlink(missing_ok=True)
                failures += 1
                continue

            print(f"  VERIFIED (openssl + a real python ssl handshake) -> crawler/certs/{host}.pem")
        except Exception as exc:  # noqa: BLE001 - report and continue to the next host
            print(f"  ERROR {type(exc).__name__}: {str(exc)[:200]}")
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
