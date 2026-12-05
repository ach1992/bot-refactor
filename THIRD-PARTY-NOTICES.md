# Third-party notices

AChBot's project-owned work is licensed under AGPL-3.0-only where the
project's copyright holders have authority to grant that license. Material
obtained from third parties remains subject to its applicable original
license and copyright notices. Users and redistributors are responsible for
observing those terms. This notice does not grant rights on behalf of
third-party copyright holders or establish permission where the applicable
rights are uncertain.

- Retained MIT-licensed material: preserve the original copyright and
  permission notice in [LICENSES/WizWiz-MIT.txt](LICENSES/WizWiz-MIT.txt).
- PHP QR Code 1.9.9, build 20130526: LGPL-3.0-or-later. Original authors'
  notices remain in the library, including its libqrencode and libfec
  ancestry. The [LGPLv3](LICENSES/LGPL-3.0.txt) and
  [GPLv3](LICENSES/GPL-3.0.txt) texts accompany the runtime in its single
  consolidated `LICENSE` file. The links here refer to the matching source.
  The corresponding editable source and original merge tool are in
  third_party/phpqrcode/ in the matching source revision. On 2026-11-24
  three obsolete GD image-destruction calls were replaced with reference
  release, with the corresponding resource comment updated. The library
  remains independently replaceable; no license-enforcement mechanism
  is imposed by AChBot.
- The Jalali date library in settings/jdf.php retains its author's
  original GNU/LGPL notice. No separate license version or additional
  permission is asserted here; its applicable original terms remain
  controlling.

- libphonenumber-for-php-lite 9.0.45 (Joshua Gigg and upstream contributors),
  including Google libphonenumber numbering metadata v9.0.45: Apache-2.0.
  The exact upstream source, metadata-version file, source provenance and
  original license are retained in third_party/libphonenumber-lite/.
  The upstream testing-only map is excluded as in its Composer archive;
  runtime source is unmodified. The original Apache-2.0 license is included
  verbatim in the single runtime LICENSE bundle. AChBot uses the existing
  native PHP mbstring extension instead of a separate mbstring polyfill.

Earlier lawful grants and independent component licenses remain unaffected.
