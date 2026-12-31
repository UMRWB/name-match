# namematch

Decides whether two names belong to the same person, across scripts and spelling systems:
陈大文 = Chan Tai Man, Сергей Иванов = Sergei Ivanov, محمد علي = Mohammed Ali, 乔治布什 = George Bush,
บารัก โอบามา = Barack Obama, Τζορτζ Μπους = জর্জ বুশ, Džordžs Klūnijs = George Clooney.

It is made for the names of people only. Companies, ships and places are not recognised, and get a score as if they were people.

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
    namematch batch crm.csv --column-a customer --column-b holder --encoding cp1252
    namematch screen "Mohamed Khatib" --list names.txt
    namematch benchmark --generate 5000              # indexed search against brute force
    namematch evaluate                               # synthetic test set
    namematch evaluate tamga --errors both           # real pairs; also: wikidata, or your own CSV / JSONL
    namematch config                                 # all settings with explanations
    namematch notes                                  # how it works, data sources, accuracy, limits

Most commands accept `--json`. `namematch COMMAND --help` lists all options.

A score from 0.85 is a `match`, from 0.65 a `review` (grey zone), below that `no_match`.

### CSV files

Commas, semicolons or tabs, in UTF-8 or UTF-16 (or `--encoding`). A file that cannot be read with certainty is refused with the number of the line: a
quotation mark that is not closed, a row with more cells than the header, no columns `name_a` and `name_b`. Files without a header have the names in the first
two columns, or where `--column-a` and `--column-b` say.

Every row of the input has its row in the output of `batch`. Where a name is empty or a word such as Unknown or N/A, the decision is `no_name` and the score
empty, because nothing was compared. Cells that a spreadsheet program would run as a formula get an apostrophe in front; `--keep-formulas` leaves them alone.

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
r.score, r.decision, r.rules        # 0.9608, 'match', ['nickname']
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

Two kinds of figures matter. The tables here are for single pairs. A search in a long list compares one name with thousands of others and raises
far more false alarms: see the stress test.

Measured on 18,476 labelled pairs of names of people. They were kept out of the training of the new models, and only their totals were looked at
during development:

| | Port of the original app | 1.6 | Now (1.7) |
|---|---|---|---|
| Wrong decisions | 1,705 (9.2%) | 465 (2.5%) | 456 (2.5%) |
| Precision | 98.1% | 98.2% | 98.5% |
| Recall | 81.1% | 96.2% | 96.0% |

The largest gains are in Hebrew (F1 49% to 98%) and Arabic (69% to 98%). `namematch notes` has the method.

Names of people in 66 languages, against English and against each other, were measured on 67,808 further held-out pairs from Wikidata.
Half of them are different people, most of those with the same surname, first name or a surname that sounds similar:

| Held-out names | Pairs | Wrong in 1.2 | Wrong now | F1 in 1.2 | F1 now |
|---|---|---|---|---|---|
| Other scripts against Latin (Greek, Thai, Hindi, Georgian, Arabic, Korean …) | 24,226 | 3,253 | 932 | 84.6% | 96.0% |
| Foreign Latin alphabets against English (Latvian, Vietnamese, Turkish …) | 14,400 | 2,038 | 933 | 83.6% | 93.1% |
| Two scripts that are not Latin (Russian and Arabic, Chinese and Thai …) | 29,182 | 4,088 | 1,294 | 83.8% | 95.4% |
| **all** | 67,808 | 9,379 | 3,159 | 84.1% | 95.1% |

Precision is 99.5%, recall 91.2%. Version 1.6 had 3,095 wrong decisions: 1.7 has a third fewer false matches (250 → 166) and 5% more missed pairs
(2,845 → 2,993). The weakest languages are Burmese (85%), Latin (87%), Esperanto (88%), Vietnamese (89%) and Yiddish (89%).
Many of the missed pairs share no word: stage names, married names, translated titles, wrong labels.

English and other Western surnames were measured on 13,302 held-out pairs with one word exchanged. The first and third group are spellings that
users of Ancestry.com marked as the same name or as another one. The common names are pairs that look alike: Reid and Reed, Parker and Barker.

| One word differs | Pairs | Wrong in 1.4 | Wrong now | False matches |
|---|---|---|---|---|
| Surnames, marked by people (Hiatt = Hyatt, but not Conn = Conner) | 5,000 | 1,385 | 804 | 1,050 → 472 |
| Common surnames that look alike | 2,049 | 559 | 171 | 522 → 53 |
| Given names, marked by people | 3,983 | 669 | 469 | 233 → 243 |
| Common given names that look alike | 270 | 34 | 18 | 32 → 14 |
| Another surname or given name | 2,000 | 9 | 8 | 9 → 8 |
| **all** | 13,302 | 2,656 | 1,470 | 1,846 → 790 |

F1 rose from 77.1% to 86.2%. These figures are for a version trained without the test pairs; the file that ships was trained again on all pairs.
Two spellings of a common surname that are not in the list of known variants often go to review: 53% match and 37% go to review (65% and 24% in 1.6).

Arabic names were also measured on a harder set of their own: 10,956 held-out pairs. In the last group every word of a name was replaced
by another spelling of it, and in half of the pairs one word was exchanged for another Arabic name, often one with the same consonants
(Hussein and Hassan, Omar and Amr).

| Arabic names | Pairs | Wrong in 1.3 | Wrong now | F1 in 1.3 | F1 now | False matches |
|---|---|---|---|---|---|---|
| English against other Latin spellings (Khalid = Chalid), namesakes | 2,956 | 326 | 264 | 87.7% | 90.2% | 16 → 3 |
| Latin against Arabic letters | 4,000 | 124 | 87 | 96.9% | 97.8% | 32 → 9 |
| Respelled word by word (Abdelrahman El-Sayed = Abd al-Rahman al-Sayyid) | 4,000 | 848 | 311 | 80.7% | 92.4% | 544 → 118 |
| **all** | 10,956 | 1,298 | 662 | 88.2% | 93.8% | 592 → 130 |

Spellings that stand for two names (Hamid is حميد or حامد) go to review. Many of the pairs that are still missed are other names of the
person: a title, a nickname, a father's name that only one side has.

Chinese names were also measured on a harder set of their own: 10,000 held-out pairs, half of them different people, many of
those with the same surname or first name. This set was measured for version 1.2 and not again.

| Chinese against Latin names | Pairs | F1 in 1.1 | F1 in 1.2 |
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
| synthetic, seed 42 | 928 | 98.1% | 99.5% | 98.8% |
| tamga sample (Cyrillic, Central Asia) | 600 | 97.5% | 98.3% | 97.9% |
| Wikidata sample (15 language groups) | 1,969 | 97.7% | 97.4% | 97.6% |

A comparison of two new names takes about 5 to 6 ms and one name against many 1.5 ms each. The data files take 3.8 MB, load in a quarter of a second on
first use and need about 85 MB of memory. Results are kept for reuse, so memory grows with the number of different names: see the stress test.

`screen` and `NameIndex.search` find the 200 names that share most letters and sounds with the query, and score the 100 most similar of them;
`--max-candidates` changes that number and `--brute-force` scores everything. A search among 15,000 names of all scripts takes about 0.2 seconds
(5.2 in 1.5), and building the index about 1 ms per name. In a list of 42,052 names the right one was among those 100 for 98.1% of 1,200 queries
(98.8% in 1.5, which compared up to 1,500).
What is not among them is not found, so use `--brute-force` when nothing may be missed.

## Stress test

Version 1.7.0, one process on a 4-core Linux server with Python 3.13 unless stated. The names are held-out names of people from Wikidata (ParaNames).
`tools/stress.py` repeats every part except the CSV files with your own list of names. The numbers of version 1.6 are given where they changed much.

**The main result: a long list still raises false alarms, but far fewer than before.** 500 people who are *not* in the list were looked up. The list mixes
all scripts, and holds some people under several spellings:

| Names in the list | A false match (1.6 → now) | From 0.90 | From 0.95 | A match or a review |
|---|---|---|---|---|
| 1,000 | 5% → **1%** of the people | 1% → 1% | 0% → 0% | 23% → 13% |
| 10,000 | 23% → **12%** | 9% → 4% | 2% → 1% | 62% → 43% |
| 100,000 | 60% → **36%** | 28% → 16% | 7% → 5% | 92% → 83% |

A single comparison is rarely wrong (0.7 false matches per 100,000 names, 1.7 in 1.6), but every search makes that many comparisons. A name alone cannot settle
this: compare the date of birth, nationality or an identifier as well. A higher threshold helps at a price: from 0.85 to 0.90 to 0.95 the share of
true pairs found falls from 91.2% to 88.0% to 80.3%.

With the other spelling of those 500 people added to the list of 100,000, 86.2% were found as a match (85.6% in 1.6) and 2.0% as a review; **11.8% were
not found**, as before. Compared directly, 7.8% of the pairs score below 0.65, because the names have little in common (Rauf Orbay, Hüseyin Rauf Bey). The other
4 in 100 are lost by the search: more similar names took the ten places of the result, or the name was not among the 100 that were compared.

**Disguised names.** 1,000 names of two or three words in Latin letters (fewer where a change does not apply), each compared with its changed form:

| Change | Match | Review | Missed |
|---|---|---|---|
| Upper or lower case, accents removed, full-width letters, invisible characters, extra punctuation, surname first | 99.8–100% | 0–0.2% | 0% |
| Title and suffix, initial for the first name, middle name or second surname added, no spaces, space inside the surname | 99.5–100% | 0–0.3% | 0–0.5% |
| S p a c e d or d.o.t.t.e.d letters | 99.8% (1.4% in 1.6) | 0.2% | 0% |
| Cyrillic look-alike letters (Jаsbіr) | 100% (62% in 1.6) | 0% | 0% |
| Digits for letters (J4sb1r S1ngh) | 98.4% | 1.5% | 0.1% |
| One typo / two / three | 96.1 / 91.1 / 87.9% | 3.9 / 7.9 / 10.0% | 0 / 1.0 / 2.1% |
| Wrong text encoding (FernÃ¡ndez) | 95.7% (86% in 1.6) | 2.5% | 1.8% |
| First name missing | 92.2% (96% in 1.6) | 7.3% | 0.5% |
| Vowels removed (Jsbr Sngh) | 91.8% | 6.9% | 1.3% |
| Scan errors (rn for m, 1 for l, 0 for o) | 89.1% | 8.7% | 2.2% |
| Surname missing | 65.9% | 31.8% | 2.3% |
| Cut off after 12 characters | 59.5% | 26.1% | **14.3%** |
| Wrong first letter of the surname (Sandhu, Dandhu) | 37.3% | 36.0% | **26.7%** |
| Words spelled backwards | 0.4% | 0.2% | **99.4%** |

**Size and load**

| Names in the list | Time to build | Memory (1.6 → now) | Search, median | Slowest of 60 |
|---|---|---|---|---|
| 1,000 | 1 s | 44 MB | 152 ms | 1.7 s |
| 10,000 | 7 s | 0.5 → 0.3 GB | 243 ms | 2.3 s |
| 100,000 | 79 s | 1.9 → 0.9 GB | 213 ms | 4.3 s |
| 140,000 | 110 s | 2.3 → 1.2 GB | 215 ms | 0.6 s |

- 10,000 pairs of a CSV file take 62 s with one process and 20 s with four, with identical results.
- 50,000 comparisons of different names in one process: a steady 5.4 to 6 ms each. Memory grew by 0.4 GB after 10,000 and 0.8 GB after 50,000 (1.2 and 2.5 GB in
  1.6), because the stores of earlier results are smaller now. With `--jobs` every process has its own.
- Eight threads that share a matcher give the same results as one, but Python runs them one at a time: use processes for speed.

**Broken input**

- 11,781 random pairs (control characters, half characters, mixed scripts): no errors, no score outside 0 to 1, every name matches itself. In 6 pairs
  the order of the two names changed the score, by up to 0.08; none was found among 3,000 pairs of real names.
- 5,000 titles, brackets, commas or accents, 100,000 spaces or a million letters without a space: at most 0.1 s. Names are cut to 500 characters and words to 80.

## Known weaknesses

Accuracy

- **Names that differ by one letter.** Daniel and Danielle Scott (0.90), Ivan Petrov and Ivan Petrova (0.97), Qin Qiang and Qin Qing (0.95) match.
- **Longer forms of a common name.** Mohammed Ali = Mohammed Ali Hassan (0.97) is a match by design. A single word is now a review: Smith and John Smith (0.72, a match in 1.6).
- **Pinyin hides the characters.** Wang Wei matches 王伟 as well as 王薇, with 1.00 each.
- **Some languages are missed more often.** Of the pairs of one person, against English, 23% are not matched for Burmese, 22% for Latin, 21% for Esperanto, 20% for Vietnamese and
  18 to 19% for Yiddish, Kurdish (Sorani), Khmer and Amharic, but only 2 to 3% for Persian, Tajik and Egyptian Arabic. Burmese also has the most false matches (3% of the pairs of
  different, similar names). People from some backgrounds are therefore missed or stopped more often than others.
- **Unrelated names of one person** (stage names, married names, Sandy Lam = 林憶蓮) cannot be found.
- **Chinese surnames in rare dialect spelling** can fall just below a review: Khaw Boon Wan = 许文远 scores 0.63.
- **Easy ways around it:** a changed first letter of the surname, or words spelled backwards.
- **People only.** Companies, ships and places are not recognised as such and get a score like any other name.

Behaviour

- **A search is a shortcut.** It compares 100 names, and the right one is among them for 98.1% of queries. `--brute-force` compares all, at about 1.5 ms per name.
- **Memory** of about 1.2 GB for a list of 140,000 names. Every process of `--jobs` has its own.
- **CSV files must be clean.** Files in other encodings need `--encoding`, and a file with a broken row is refused as a whole.
- **Settings for organisations are gone** since 1.7. A configuration file of an older version that contains them is refused; delete the lines with `organisation_` and `entity_type`.
- **There is no date of birth, nationality, list update or audit log.** For screening it can only be a first step, with a person who decides.

## Tests

    python -m unittest

The tests include 800 pairs decided by the original app. `tools/` contains the scripts that build the learned data.

## Data and licences

The files in `namematch/data` are derived from these sources and stay under their licences:

| Source | Used for | Licence |
|---|---|---|
| [rigour](https://github.com/opensanctions/rigour) (from Wikidata) | name reference pack | MIT |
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
