# Rebuilding the bundled data

These scripts are not needed to use namematch. They need only the standard library, too.

    python tools/train_transliteration.py arab pairs.tsv arab.txt --exclude evaluation_names.txt
    python tools/merge_foreign.py arab.txt hebr.txt cyrl.txt han.txt kata.txt hang.txt
    python tools/build_organisation_data.py /path/to/rigour/resources/names

`train_transliteration.py` learns a letter model and a word dictionary from lines of `Latin name <TAB> native name`. The bundled
files were made from the `data/wd_*` files of [NETransliteration-COLING2018](https://github.com/steveash/NETransliteration-COLING2018)
(CC0) and, for Cyrillic, the Wikidata snapshot in [tamga-benchmark](https://github.com/alibek-git/tamga-benchmark) (CC0), without
any name that is used in the evaluation described in `namematch notes`. `merge_foreign.py` keeps the entries that are already in
`foreign.txt.gz`; it is safe to run twice.
