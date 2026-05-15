LinSCP vendored Debian packages
===============================

These .deb files are kept permanently for sandbox/offline validation of the
OpenSSH SFTP path. They are not the preferred install path on Fedora.

Preferred stock Fedora install:

    sudo dnf install -y gcc-c++ make sqlite sqlite-devel python3 python3-tkinter openssh-clients

Make targets:

    make fedora-deps-print   # print the Fedora command
    make fedora-deps         # run the Fedora command
    make debs                # verify staged Debian packages and show metadata
    make install-debs        # install staged Debian packages on Debian-like systems

Packages currently staged:

- openssh-client_10.0p1-7+deb13u2_amd64.deb
- libfido2-1_1.15.0-1+b1_amd64.deb

Known extra Debian runtime dependency not yet vendored:

- libcbor0.10_0.10.2-2_amd64.deb
  URL: https://ftp.debian.org/debian/pool/main/libc/libcbor/libcbor0.10_0.10.2-2_amd64.deb
  SHA256: 2457686e375dcb7567ba01da6638a0711e2a55725d084d65de44dd11bb1f52e2

If dpkg reports that libfido2-1 depends on libcbor0.10, add that package to
/debs and rerun:

    sha256sum debs/libcbor0.10_0.10.2-2_amd64.deb
    sudo ./scripts/install-vendored-debs.sh

SHA256SUMS is checked by scripts/install-vendored-debs.sh before package use.
