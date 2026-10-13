"""Fetch the missing CA intermediates for the two sites that send an incomplete chain.

WHY this exists: `immigration.gov.np` and `election.gov.np` serve a valid leaf certificate but omit
the intermediate that links it to a public root, so verification fails. The fix recorded in
docs/crawl-targets.md rule 8 is to SUPPLY the missing intermediate -- never to disable verification.
An unverified chain would let anyone on the network path serve us forged government pages that Saral
would then cite to a citizen as official.

The intermediate's download URL is not guessed: it is read from the leaf's own Authority Information
Access extension ("CA Issuers"), published by the CA. We then PROVE the result before saving it:
the intermediate must actually have signed the leaf, and the chain must verify against certifi's
roots. Nothing is trusted because of where it was downloaded from.

Run: .venv\\Scripts\\python.exe scripts/fetch_intermediates.py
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


def openssl(args: list[str], stdin: str | bytes | None = None) -> subprocess.CompletedProcess:
    """Run openssl. Binary in/out stays bytes; text mode replaces undecodable bytes rather than
    crashing, because openssl's own messages are not UTF-8 on a Windows console."""
    if isinstance(stdin, bytes):
        return subprocess.run(["openssl", *args], input=stdin, capture_output=True, check=False)
    return subprocess.run(
        ["openssl", *args],
        input=stdin,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,  # a non-zero exit IS the answer we read; never raise
    )


def ca_issuer_url(pem: str) -> str:
    """Read the intermediate's URL from the leaf's AIA extension. Not guessed -- published by the CA."""
    out = openssl(["x509", "-noout", "-ext", "authorityInfoAccess"], pem).stdout
    found = re.search(r"CA Issuers - URI:(\S+)", out)
    if not found:
        raise SystemExit("no CA Issuers URI in the leaf's AIA extension; cannot proceed")
    return found.group(1)


def to_pem(raw: bytes) -> str:
    """CAs serve DER (.cer/.crt) or PEM. Normalise to PEM."""
    if b"-----BEGIN CERTIFICATE-----" in raw:
        return raw.decode("ascii")
    done = openssl(["x509", "-inform", "DER", "-outform", "PEM"], raw)
    if done.returncode != 0:
        raise SystemExit(f"could not parse the downloaded certificate: {done.stderr[:200]!r}")
    return done.stdout.decode("ascii")


def signed_the_leaf(intermediate: str, leaf: str) -> bool:
    """Prove this intermediate really issued that leaf, rather than trusting the download."""
    with_tmp = CERTS_DIR / "_verify_tmp.pem"
    with_tmp.write_text(intermediate, encoding="ascii")
    try:
        # -partial_chain: treat the intermediate as the trust anchor for this one check.
        done = openssl(
            ["verify", "-partial_chain", "-trusted", str(with_tmp)],
            leaf,
        )
        return done.returncode == 0
    finally:
        with_tmp.unlink(missing_ok=True)


def chains_to_a_public_root(intermediate: str, leaf: str) -> bool:
    """The whole point: leaf + intermediate must verify against certifi's real roots."""
    with_tmp = CERTS_DIR / "_chain_tmp.pem"
    with_tmp.write_text(intermediate, encoding="ascii")
    try:
        done = openssl(
            ["verify", "-CAfile", certifi.where(), "-untrusted", str(with_tmp)],
            leaf,
        )
        return done.returncode == 0
    finally:
        with_tmp.unlink(missing_ok=True)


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
            # Ask openssl for the fingerprint as text; piping DER back through a text pipe is what
            # broke the first version of this script.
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
            out.write_text(intermediate, encoding="ascii")
            print(f"  VERIFIED and saved -> {out.relative_to(CERTS_DIR.parent.parent)}")
        except Exception as exc:  # noqa: BLE001 - report and continue to the next host
            print(f"  ERROR {type(exc).__name__}: {str(exc)[:200]}")
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
