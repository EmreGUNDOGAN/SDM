# Upstream notices

SDM is a personal adaptation of WN Download Manager:
https://github.com/a160k/wn-download-manager

The upstream README declares the project MIT licensed, but the inspected
revision does not include a standalone LICENSE file or a complete MIT notice.
The original notices/UPSTREAM-README.md and notices/UPSTREAM-README.TR.md are retained without modification
to preserve the upstream license declaration and attribution.

The upstream documentation credits MC Download Manager by Mesut Çevik as
its inspiration: https://github.com/mstcvk/mc-download-manager

Application branding changes do not transfer authorship of upstream code.
Third-party dependencies retain their respective licenses.

## libtorrent

libtorrent 2.0.14 is used through its CPython Windows wheel. Copyright Arvid
Norberg and the libtorrent contributors; BSD license retained unmodified in
`notices/libtorrent-LICENSE.txt` and included in application package data.
Official source https://github.com/arvidn/libtorrent/tree/v2.0.14.
The libtorrent license text is retained; only the extra trailing blank line was removed.

## libarchive test fixtures

The three unmodified uuencoded multipart RAR test fixtures under
`tests/fixtures/rar/` come from libarchive, pinned revision
`eb57ffefe20e98eb7ba05829ee1c23b90e589a71`. Their source, byte hashes and original
license are retained in that folder. These are test data, excluded from the
application package. Official source https://github.com/libarchive/libarchive.

## JetBrains Mono

JetBrains Mono 2.304 (Regular, Medium, SemiBold, Bold) is bundled unmodified
under the SIL Open Font License 1.1. Copyright and full license:
`assets/fonts/JetBrainsMono-OFL.txt` (included in the application assets).
Official source: https://github.com/JetBrains/JetBrainsMono
Pinned revision: `cd5227bd1f61dff3bbd6c814ceaf7ffd95e947d9`.
The fonts are registered privately by SDM, without a system font installation.
