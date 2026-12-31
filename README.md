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
| Wrong decisions | 2,222 (10.9%) | 790 (3.9%) |
| Precision | 97.7% | 97.9% |
| Recall | 78.3% | 93.6% |

The largest gains are in Hebrew (F1 49% to 98%), Arabic (69% to 98%) and organisations (OFAC: 73% to 87%). The weakest cases are
translated organisation names and Chinese names in dialect spelling (below). `namematch notes` has the full table and method.

Names of people in 66 languages, against English and against each other, were measured on 67,808 further held-out pairs from Wikidata.
Half of them are different people, most of those with the same surname, first name or a surname that sounds similar:

| Held-out names | Pairs | Wrong in 1.2 | Wrong now | F1 in 1.2 | F1 now |
|---|---|---|---|---|---|
| Other scripts against Latin (Greek, Thai, Hindi, Georgian, Arabic, Korean …) | 24,226 | 3,253 | 906 | 84.6% | 96.1% |
| Foreign Latin alphabets against English (Latvian, Vietnamese, Turkish …) | 14,400 | 2,038 | 1,022 | 83.6% | 92.4% |
| Two scripts that are not Latin (Russian and Arabic, Chinese and Thai …) | 29,182 | 4,088 | 1,167 | 83.8% | 95.9% |
| **all** | 67,808 | 9,379 | 3,095 | 84.1% | 95.3% |

Precision is 99.2%, recall 91.6%. The weakest languages are Burmese, Latin and Vietnamese (86%), Esperanto (88%) and Welsh (89%).
Many of the missed pairs share no word: stage names, married names, translated titles, wrong labels.

English and other Western surnames were measured on 13,302 held-out pairs with one word exchanged. The first and third group are spellings that
users of Ancestry.com marked as the same name or as another one. The common names are pairs that look alike: Reid and Reed, Parker and Barker.

| One word differs | Pairs | Wrong in 1.4 | Wrong now | False matches |
|---|---|---|---|---|
| Surnames, marked by people (Hiatt = Hyatt, but not Conn = Conner) | 5,000 | 1,385 | 838 | 1,050 → 605 |
| Common surnames that look alike | 2,049 | 559 | 172 | 522 → 85 |
| Given names, marked by people | 3,983 | 669 | 480 | 233 → 223 |
| Common given names that look alike | 270 | 34 | 16 | 32 → 14 |
| Another surname or given name | 2,000 | 9 | 7 | 9 → 7 |
| **all** | 13,302 | 2,656 | 1,513 | 1,846 → 934 |

F1 rose from 77.1% to 86.2%. "Now" is version 1.5; 1.6 has the same result but for four pairs (1,517). These figures are for a version trained without the test pairs; the file that ships was trained again on all pairs.
Two spellings of a common surname that are not in the list now go to review more often: 65% match and 24% go to review, before 85% matched.

Arabic names were also measured on a harder set of their own: 10,956 held-out pairs. In the last group every word of a name was replaced
by another spelling of it, and in half of the pairs one word was exchanged for another Arabic name, often one with the same consonants
(Hussein and Hassan, Omar and Amr).

| Arabic names | Pairs | Wrong in 1.3 | Wrong now | F1 in 1.3 | F1 now | False matches |
|---|---|---|---|---|---|---|
| English against other Latin spellings (Khalid = Chalid), namesakes | 2,956 | 326 | 268 | 87.7% | 90.0% | 16 → 4 |
| Latin against Arabic letters | 4,000 | 124 | 88 | 96.9% | 97.8% | 32 → 9 |
| Respelled word by word (Abdelrahman El-Sayed = Abd al-Rahman al-Sayyid) | 4,000 | 848 | 309 | 80.7% | 92.4% | 544 → 123 |
| **all** | 10,956 | 1,298 | 665 | 88.2% | 93.8% | 592 → 136 |

"Now" is version 1.4; 1.6 has 656 wrong. Spellings that stand for two names (Hamid is حميد or حامد) go to review. Many of the pairs that are still missed are other names of the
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
| synthetic, seed 42 | 928 | 97.8% | 99.7% | 98.7% |
| tamga sample (Cyrillic, Central Asia) | 600 | 97.5% | 98.3% | 97.9% |
| Wikidata sample (15 language groups) | 1,969 | 96.3% | 97.0% | 96.6% |

A comparison of two new names takes about 6 ms and one name against many 1.5 ms each. The data files take 3.8 MB, load in a quarter of a second on
first use and need about 85 MB of memory in all.

`screen` and `NameIndex.search` find the 200 names that share most letters and sounds with the query, and score the 100 most similar of them;
`--max-candidates` changes that number and `--brute-force` scores everything. A search among 15,000 names of all scripts takes 0.26 seconds
(5.2 in 1.5), and building the index about 1 ms per name. In a list of 42,052 names the right one was among those 100 for 98.1% of 1,200 queries
(98.8% in 1.5, which compared up to 1,500).
What is not among them is not found, so use `--brute-force` when nothing may be missed.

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
| [Names](https://github.com/tfmorris/Names) (copy of DallanQ/Names) | surname and given-name pairs marked by users of Ancestry.com, frequent names | Apache 2.0 |
| [WeRelate](https://www.werelate.org) variant names, through [Names](https://github.com/tfmorris/Names) and [nama](https://github.com/rootsdev/nama) | part of the list of known variants | CC BY-SA |
| [CMU Pronouncing Dictionary](https://github.com/cmusphinx/cmudict), © Carnegie Mellon University | which surnames sound alike | BSD, notice in `namematch notes` |
| [tamga-benchmark](https://github.com/alibek-git/tamga-benchmark) | test sample; Wikidata snapshot (CC0) for Cyrillic | CC BY 4.0 |
| [double-metaphone](https://github.com/words/double-metaphone) | algorithm | MIT |
| [nicknames](https://github.com/carltonnorthern/nicknames), [pypinyin](https://github.com/mozillazg/python-pinyin), [ToJyutping](https://github.com/CanCLID/ToJyutping), [OpenCC](https://github.com/BYVoid/OpenCC), [anyascii](https://github.com/anyascii/anyascii) | nicknames, Han readings, character folding, transliteration | see the projects |
