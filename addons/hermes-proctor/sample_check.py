"""Independent check of the committed demo tree, not the working tree."""
import re
import subprocess
import sys


def main():
    git, commit, hooks = sys.argv[1:]
    if git != '/usr/bin/git' or not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise SystemExit(1)
    base = [git, '-c', 'core.hooksPath=' + hooks, '--no-replace-objects']
    def read(*args):
        return subprocess.run(base + list(args), check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=10).stdout
    if not re.fullmatch(rb'100644 blob [0-9a-f]{40}\tcandidate\.txt\n', read('ls-tree', '-r', commit)):
        raise SystemExit(1)
    if read('show', commit + ':candidate.txt') != b'proctor sample candidate\n':
        raise SystemExit(1)
    print('PASS: independent committed-content check')

if __name__ == '__main__':
    main()
