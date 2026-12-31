# Rebuilding the bundled data

These scripts are not needed to use namematch. They need only the standard library, too.

    python tools/train_transliteration.py arab pairs.tsv arab.txt --exclude evaluation_names.txt
    python tools/merge_foreign.py arab.txt hebr.txt cyrl.txt han.txt kata.txt hang.txt
    python tools/train_chinese.py pairs.tsv chinese.txt --exclude evaluation_names.txt
    python tools/fit_chinese.py labelled_pairs.json namematch/data/chinese_trees.json.gz
    python tools/train_spelling.py grek names.tsv grek.txt                       # once per script, and latn
    python tools/build_spelling.py latin_names.txt namematch/data/spelling.txt.gz *.txt
    python tools/fit_evidence.py labelled_pairs.json namematch/data/evidence_trees.json.gz
    python tools/train_arabic.py names.tsv namematch/data/arabic.txt.gz
    python tools/fit_arabic.py labelled_pairs.json namematch/data/arabic_trees.json.gz
    python tools/train_variants.py words pairs.tsv surnames.txt given_names.txt namematch/data/variants.json.gz
    python tools/train_variants.py names labelled_pairs.json namematch/data/variants.json.gz
    python tools/fit_strangers.py find people.json names.txt hits.json
    python tools/fit_strangers.py fit pairs.json namematch/data/strangers_trees.json.gz
    python tools/compact_data.py full_data_directory namematch/data              # last: leaves out what the models know anyway

`train_transliteration.py` learns a letter model and a word dictionary from lines of `Latin name <TAB> native name`. The bundled
files were made from the `data/wd_*` files of [NETransliteration-COLING2018](https://github.com/steveash/NETransliteration-COLING2018)
(CC0) and, for Cyrillic, the Wikidata snapshot in [tamga-benchmark](https://github.com/alibek-git/tamga-benchmark) (CC0), without
any name that is used in the evaluation described in `namematch notes`. `merge_foreign.py` keeps the entries that are already in
`foreign.txt.gz`; it is safe to run twice.

`train_chinese.py` learns how each Chinese character is spelled in Latin letters, from the same kind of lines (`gzip` the result into
`namematch/data/chinese.txt.gz`). `fit_chinese.py` then learns how to weigh that evidence, from a JSON list of
`[Latin name, Chinese name, 1 or 0]`. Its names must be left out of the training of the spellings; for the bundled files the
spellings were trained again on all names afterwards. It uses `boosting.py` and needs several minutes.

`train_spelling.py` learns the spelling of names in one script, or in the Latin alphabets of other languages (`latn`), from lines of
`language <TAB> Latin name <TAB> native name`. Most scripts take about a minute, `latn` five. `build_spelling.py` joins the
results and adds how frequent each Latin word is. The bundled file was made from [ParaNames](https://github.com/bltlab/paranames)
v2024.05.07.0 (names of people in Wikidata, CC0). People were divided by a hash of their Wikidata number: 70% for the spellings, 14%
for `fit_evidence.py`, 8% for development and 8% for the final test. All names of the other evaluation sets were left out as well.

`fit_evidence.py` learns how to weigh that evidence from a JSON list of `[name, name, 1 or 0]`. Besides pairs of the same and of
different people it needs names in which one word was exchanged for that of someone else, otherwise a shared first name counts too
much. A fourth value is the weight of a pair (5 for strangers that an earlier version found alike). It takes about 30 minutes.

`compact_data.py` takes the files as the other scripts write them and leaves out the names that the learned models get right without a table,
then sorts every table, because the program searches them in place. It must run last: the other scripts need the full tables, which are in the
repository's history (version 1.5.0). It takes about 30 seconds.

`train_arabic.py` learns which Arabic words each Latin spelling stands for, from lines of `name in Arabic letters <TAB> Latin name <TAB>
weight` (names in ParaNames, the same division of the people as above; it takes seconds and needs `spelling.txt.gz`). `fit_arabic.py`
learns how to weigh that evidence, in about two minutes, from the same kind of list as `fit_evidence.py`. Its people must be left out of
the dictionary; for the bundled file the dictionary was made again from all names afterwards.

`train_variants.py words` learns which spelling changes make a variant of a Latin name, from pairs of words marked by people; `names` then learns
how to weigh the words of a whole name, from pairs with words that were not in the first step. For the bundled file the first step was
repeated with all words afterwards. The pairs are from [Names](https://github.com/tfmorris/Names) (Apache 2.0). Each step takes a few minutes.

`fit_strangers.py` trains the last check, against the look-alikes that searches in long lists find. It needs the files of all steps above. `find`
looks up people in a list of names of other people and keeps the best hits; `fit` learns from these and from ordinary labelled pairs. The people
and the list must come from different parts of the division above, otherwise the list holds the same people under other spellings. For the
bundled file 2,400 people were looked up in 40,000 names, and 1,200 others in another 40,000; `fit` took seven minutes.

`stress.py` does not build anything: it repeats the stress test in the main README with a list of names of your own.
