# namematch

Decides whether two names belong to the same person or organisation, across scripts and spelling systems:
陈大文 = Chan Tai Man, Сергей Иванов = Sergei Ivanov, محمد علي = Mohammed Ali, 乔治布什 = George Bush,
บารัก โอบามา = Barack Obama, Τζορτζ Μπους = জর্জ বুশ, Džordžs Klūnijs = George Clooney.

It started as a Python port of the NameMatch HTML app and has since become more accurate. It uses only the Python standard library (3.9 or later), works offline, and
can be used from the command line or as a library.

## Install

Nothing has to be installed: run `python -m namematch` in this folder. To get the `namematch` command everywhere:

    pip install .

## Command line

    namematch match "陈大文" "Chan Tai Man"          # score, decision, rules
    namematch match -e "Wei Zhang" "张伟"            # all four stages explained
    namematch match                                  # asks for names
    namematch examples                               # 18 example pairs
    namematch parse "王伟 (Wang Wei)"                # normalisation and transliteration only
    namematch batch pairs.csv -o scored.csv          # columns name_a, name_b; other columns are kept
    namematch screen "Mohamed Khatib" --list names.txt
    namematch benchmark --generate 5000              # indexed search against brute force
    namematch evaluate                               # synthetic test set
    namematch evaluate tamga --errors both           # real pairs; also: wikidata, or your own CSV / JSONL
    namematch config                                 # all settings with explanations
    namematch notes                                  # how it works, data sources, accuracy, limits

Most commands accept `--json`. `namematch COMMAND --help` lists all options.

A score from 0.85 is a `match`, from 0.65 a `review` (grey zone), below that `no_match`.

### Settings

Every weight, cap and rule can be changed for one run or kept in a file:

    namematch match "Bill Gates" "William Gates" --set use_nicknames=off --threshold 0.9
    namematch config --set threshold=0.9 --save my.json
    namematch match "Li Wei" "Wei Li" --config my.json

### Your own test set

Labelled pairs come from a CSV or TSV file (`name_a,name_b,label,category,note`; label 1 = same, 0 = different) or a JSONL file.

    namematch evaluate pairs.csv --bootstrap --calibrate --save-config tuned.json
    namematch evaluate pairs.csv --save-model meta.json      # train the meta-classifier
    namematch match "Li Wei" "Wei Li" --model meta.json

### Optional servers

Nothing is sent anywhere unless you ask for it with `--adjudicate llm` or `--embed`; the names then go to that server.

    export NAMEMATCH_LLM_KEY=...                             # not needed for servers without keys
    namematch match "Smith, Catherine" "Katherine Smyth" --adjudicate llm --llm-url http://localhost:8000/v1 --llm-model my-model
    namematch evaluate --train-meta --embed                  # BGE-M3 through a local Ollama
    namematch endpoint llm                                   # test the connection

`--adjudicate rules` settles grey-zone pairs offline with fixed rules. Both clients have only been tested against a mock
server, not against a live model.

## Library

```python
import namematch

r = namematch.match("Bill Gates", "William H. Gates")
r.score, r.decision, r.rules        # 0.9496, 'match', ['nickname']
print(r.explain())                  # all four stages
r.to_dict(trace=True)               # ready for JSON

from namematch import NameMatcher

matcher = NameMatcher(threshold=0.9, use_partial_names=False)
matcher.score("王伟", "Wang Wei")
matcher.match("Wei Li", "Li Wei", order_a="given-first")

index = matcher.index(["Muhammad Al-Khatib", "王伟明"])
index.add("Jane Roe", {"id": 17})   # any object can be attached
for hit in index.search("Wang Weiming", top=5).hits:
    print(hit.score, hit.name, hit.meta)

from namematch import Evaluation, load_pairs, adjudicate

ev = Evaluation(matcher, load_pairs("pairs.csv"), jobs=4)
ev.at().f1, ev.ranking(), ev.by_category(), ev.errors("fp")
adjudicate(r, matcher.config)       # grey-zone rules; pass an LLMAdjudicator to use a model
```

On Windows and macOS, scripts that use `jobs` need the usual `if __name__ == "__main__":` guard.

## Accuracy and speed

Measured on 20,313 labelled pairs. They were kept out of the training of the new models, and only their totals were looked at
during development:

| | Port of the original app | Now |
|---|---|---|
| Wrong decisions | 2,222 (10.9%) | 787 (3.9%) |
| Precision | 97.7% | 98.1% |
| Recall | 78.3% | 93.4% |

The largest gains are in Hebrew (F1 49% to 98%), Arabic (69% to 98%) and organisations (OFAC: 73% to 87%). The weakest cases are
translated organisation names and Chinese names in dialect spelling (below). `namematch notes` has the full table and method.

Names of people in 66 languages, against English and against each other, were measured on 67,808 further held-out pairs from Wikidata.
Half of them are different people, most of those with the same surname, first name or a surname that sounds similar:

| Held-out names | Pairs | Wrong in 1.2 | Wrong now | F1 in 1.2 | F1 now |
|---|---|---|---|---|---|
| Other scripts against Latin (Greek, Thai, Hindi, Georgian, Arabic, Korean …) | 24,226 | 3,253 | 1,036 | 84.6% | 95.6% |
| Foreign Latin alphabets against English (Latvian, Vietnamese, Turkish …) | 14,400 | 2,038 | 1,070 | 83.6% | 92.0% |
| Two scripts that are not Latin (Russian and Arabic, Chinese and Thai …) | 29,182 | 4,088 | 1,299 | 83.8% | 95.4% |
| **all** | 67,808 | 9,379 | 3,405 | 84.1% | 94.7% |

Precision is 99.4%, recall 90.5%. The weakest languages are Burmese and Latin (84%), Vietnamese (86%), Esperanto (87%) and Welsh (88%).
Many of the missed pairs share no word: stage names, married names, translated titles, wrong labels.

Arabic names were also measured on a harder set of their own: 10,956 held-out pairs. In the last group every word of a name was replaced
by another spelling of it, and in half of the pairs one word was exchanged for another Arabic name, often one with the same consonants
(Hussein and Hassan, Omar and Amr).

| Arabic names | Pairs | Wrong in 1.3 | Wrong now | F1 in 1.3 | F1 now | False matches |
|---|---|---|---|---|---|---|
| English against other Latin spellings (Khalid = Chalid), namesakes | 2,956 | 326 | 268 | 87.7% | 90.0% | 16 → 4 |
| Latin against Arabic letters | 4,000 | 124 | 88 | 96.9% | 97.8% | 32 → 9 |
| Respelled word by word (Abdelrahman El-Sayed = Abd al-Rahman al-Sayyid) | 4,000 | 848 | 309 | 80.7% | 92.4% | 544 → 123 |
| **all** | 10,956 | 1,298 | 665 | 88.2% | 93.8% | 592 → 136 |

Spellings that stand for two names (Hamid is حميد or حامد) go to review. Many of the pairs that are still missed are other names of the
person: a title, a nickname, a father's name that only one side has.

Chinese names were also measured on a harder set of their own: 10,000 held-out pairs, half of them different people, many of
those with the same surname or first name.

| Chinese against Latin names | Pairs | F1 in 1.1 | F1 now |
|---|---|---|---|
| Western names in Chinese characters (威廉·格萊斯頓) | 5,999 | 89.5% | 94.5% |
| Hong Kong, Taiwan, Singapore, Korea, Japan, Vietnam and other short names | 3,312 | 71.1% | 80.7% |
| Pinyin | 476 | 98.4% | 99.9% |
| all: wrong decisions | 10,000 | 1,313 | 826 |

An English first name with a Chinese surname (Sandy Lam = 林憶蓮) is deliberately no match: the names share only the surname,
and every other Lam would match as well.

The bundled samples are easier or known to the matcher, so expect lower figures on your own data:

| Bundled set | Pairs | Precision | Recall | F1 |
|---|---|---|---|---|
| synthetic, seed 42 | 928 | 97.1% | 99.0% | 98.0% |
| tamga sample (Cyrillic, Central Asia) | 600 | 97.5% | 98.3% | 97.9% |
| Wikidata sample (15 language groups) | 1,969 | 96.7% | 96.7% | 96.7% |

A comparison of two new names takes 6 to 7 ms, one name against many about 2 ms each, and the data files load in under a second on
first use. `screen` scores only names that
share a phonetic key with the query; `--brute-force` scores everything.

## Tests

    python -m unittest

The tests include 800 pairs decided by the original app. `tools/` contains the scripts that build the learned data.

## Data and licences

The files in `namematch/data` are derived from these sources and stay under their licences:

| Source | Used for | Licence |
|---|---|---|
| [rigour](https://github.com/opensanctions/rigour) (from Wikidata) | name reference pack, legal forms, organisation words | MIT |
| [JMnedict](https://www.edrdg.org/enamdict/enamdict_doc.html) (EDRDG) | Japanese name readings | CC BY-SA 4.0 |
| [Unihan](https://www.unicode.org/reports/tr38/) | Han readings | Unicode licence |
| [Wikidata](https://www.wikidata.org) labels | names in Arabic, Hebrew, Cyrillic, Han, katakana, Hangul, partly through [NETransliteration](https://github.com/steveash/NETransliteration-COLING2018); test sample | CC0 |
| [ParaNames](https://github.com/bltlab/paranames) (Sälevä and Lignos, LREC-COLING 2024; from Wikidata) | spelling of names in 25 scripts and in foreign Latin alphabets, Latin spellings of Arabic names | data CC0, code MIT |
| [tamga-benchmark](https://github.com/alibek-git/tamga-benchmark) | test sample; Wikidata snapshot (CC0) for Cyrillic | CC BY 4.0 |
| [double-metaphone](https://github.com/words/double-metaphone) | algorithm | MIT |
| [nicknames](https://github.com/carltonnorthern/nicknames), [pypinyin](https://github.com/mozillazg/python-pinyin), [ToJyutping](https://github.com/CanCLID/ToJyutping), [OpenCC](https://github.com/BYVoid/OpenCC), [anyascii](https://github.com/anyascii/anyascii) | nicknames, Han readings, character folding, transliteration | see the projects |
