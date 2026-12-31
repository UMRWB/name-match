# Rebuilding the bundled data

These scripts are not needed to use namematch. They need only the standard library, too.

    python tools/train_transliteration.py arab pairs.tsv arab.txt --exclude evaluation_names.txt
    python tools/merge_foreign.py arab.txt hebr.txt cyrl.txt han.txt kata.txt hang.txt
    python tools/train_chinese.py pairs.tsv chinese.txt --exclude evaluation_names.txt
    python tools/fit_chinese.py labelled_pairs.json namematch/data/chinese_trees.json.gz
    python tools/build_organisation_data.py /path/to/rigour/resources/names

`train_transliteration.py` learns a letter model and a word dictionary from lines of `Latin name <TAB> native name`. The bundled
files were made from the `data/wd_*` files of [NETransliteration-COLING2018](https://github.com/steveash/NETransliteration-COLING2018)
(CC0) and, for Cyrillic, the Wikidata snapshot in [tamga-benchmark](https://github.com/alibek-git/tamga-benchmark) (CC0), without
any name that is used in the evaluation described in `namematch notes`. `merge_foreign.py` keeps the entries that are already in
`foreign.txt.gz`; it is safe to run twice.

`train_chinese.py` learns how each Chinese character is spelled in Latin letters, from the same kind of lines (`gzip` the result into
`namematch/data/chinese.txt.gz`). `fit_chinese.py` then learns how to weigh that evidence, from a JSON list of
`[Latin name, Chinese name, 1 or 0]`. Its names must be left out of the training of the spellings; for the bundled files the
spellings were trained again on all names afterwards. It uses `boosting.py` and needs several minutes.
