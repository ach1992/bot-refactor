"""Reusable current-schema test fixture; not a standalone historical suite."""
from __future__ import annotations
RUNNER=r'''<?php
error_reporting(E_ALL);
set_error_handler(static function($level,$text) {
    if ($level!==E_DEPRECATED) throw new ErrorException($text,0,$level);
    return true;
});
require __DIR__.'/settings/gift2all.php';
'''
