"""Compile exact PHP fixture functions once per generated driver.

No persistent snapshot: each fixture extracts the requested functions from
its own checkout, then each request remains a separate PHP process. Actual
route evaluation, SQL connections and failure assertions remain in the suite.
"""
import json
import subprocess


def write_extracted_driver(path, source, root, functions):
    anchor = "require_once $root.'/tools/source_scan.php';"
    if source.count(anchor) != 1:
        raise RuntimeError('Missing unique fixture source boundary')
    extract = r'''require $argv[1].'/tools/source_scan.php';
$result=[];
foreach (json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR) as $file=>$names)
    $result[$file]=achbotExtractFunctions($argv[1].'/'.$file,$names);
echo var_export($result,true);
'''
    result = subprocess.run(['php', '-r', extract, str(root)],
                            input=json.dumps(functions), text=True,
                            capture_output=True, timeout=20)
    if result.returncode:
        raise RuntimeError('Fixture source extraction failed: '+result.stderr[-4000:])
    compiled = r'''
function fixtureExtractFunction(string $path,string $name): string {
    static $functions=__FIXTURE_FUNCTIONS__;
    $prefix=$GLOBALS['root'].'/';
    if (!str_starts_with($path,$prefix))
        throw new RuntimeException('Unknown route fixture source: '.$path);
    $file=substr($path,strlen($prefix));
    if (!isset($functions[$file][$name]))
        throw new RuntimeException('Unknown route fixture function: '.$file.'::'.$name);
    return $functions[$file][$name];
}
'''.replace('__FIXTURE_FUNCTIONS__', result.stdout)
    path.write_text(source.replace('achbotExtractFunction(', 'fixtureExtractFunction(')
                    .replace(anchor, anchor+'\n'+compiled), encoding='utf-8')
