import os, glob, subprocess, sys, sentencepiece, ctranslate2
site = os.path.dirname(os.path.dirname(sentencepiece.__file__))
args = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onefile', '--windowed', '--name', 'BabelChat', '--icon', 'icon.ico',
        '--collect-all', 'lupa', '--collect-binaries', 'ctranslate2', '--hidden-import', 'ctranslate2', '--collect-all', 'sentencepiece',
        '--collect-data', 'sacremoses', '--hidden-import', 'sacremoses', '--hidden-import', 'argostranslate.tokenizer',
        '--hidden-import', 'argostranslate.apply_bpe']
for m in ('torch', 'scipy', 'tensorflow', 'transformers', 'pandas', 'matplotlib', 'stanza'): args += ['--exclude-module', m]
for libs in glob.glob(os.path.join(site, '*.libs')):
    if os.path.basename(libs).split('.')[0] in ('sentencepiece', 'ctranslate2', 'numpy'):
        for f in glob.glob(os.path.join(libs, '*.dll')):
            args += ['--add-binary', f + ';' + os.path.basename(libs)]
            args += ['--add-binary', f + ';.']
for f in ('slang.json', 'names.json', 'gamedict.json', 'frizqt_cyr.ttf', 'frizqt.ttf', 'NotoSans-Regular.ttf'): args += ['--add-data', f + ';.']
args.append('babelchat.pyw')
print([a for a in args if a.endswith('.dll;.')])
r = subprocess.run(args, capture_output=True, text=True)
print(r.stderr.strip().splitlines()[-1])
