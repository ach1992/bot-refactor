# PHP QR Code corresponding source

These are the editable library and merge-tool files from PHP QR Code
1.9.9 (build 20130526), upstream Git revision
863ffffac4c9d22e522464e325cbcbadfbb26470. The LGPLv3 and GPLv3 texts
are in the repository's LICENSES directory. The original author notices
are retained.

The only modification to the upstream source used by the merged runtime is
in lib/full/qrimage.php: two ImageDestroy($image) calls and one
ImageDestroy($base_image) call were replaced with unset, with the
corresponding GD resource comment updated (2026-11-24). This is the
source-level equivalent of the existing runtime modification.

To regenerate the current merged library, copy this directory to a
disposable directory outside the webroot and run:

    mkdir -p lib/merged
    php tools/merge.php

The output lib/merged/phpqrcode.php must match the repository's
phpqrcode/phpqrcode.php byte for byte. Generated caches, examples and HTML
documentation are not needed to rebuild this merged configuration and are
not included. The runtime's qrlib.php is AChBot's existing thin loader.
The editable source, configuration, header, version and original merge
script are distributed with the exact repository source, not installed
as executable web files.
