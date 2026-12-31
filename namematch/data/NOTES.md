# NameMatch build notes

This package is a port of the NameMatch HTML app. The first part describes what was improved after the port, the second the
port itself. The third part is the app's own build log: what each stage does, why, and the accuracy its author measured.
Figures in the build log on the full tamga-benchmark (4,404 pairs) and the full Wikidata halves come from the app and were
not measured again. "This app", "the page" and "browser" there refer to the HTML app.

## People only, and fewer false alarms in long lists (version 1.7)

A stress test of version 1.6 showed what single pairs do not: a search in a long list found a false match for most people, and some changes to a name hid it.

**Organisations are gone.** The module, its vocabulary, its settings and `--entity-type` were removed; the names of people get the same decisions
as before (0 of 16,099 development pairs changed). Configuration files with an `organisation_…` setting or `entity_type` are refused as unknown.
Passages about organisations further down describe earlier versions.

**The check for look-alikes** (`strangers.py`). All models were trained on pairs of names, but a search compares a name with thousands of others and keeps the most
similar strangers, which such pairs hardly contain. So 2,400 people were looked up among 40,000 names of other people, and 1,200 more among another 40,000, and a
last model (400 small trees) learned from the best hits together with ordinary pairs. It looks at every pair that scores 0.60 or more and is not
the same name letter by letter. Its inputs are the evidence of the earlier models, their scores, the scripts, how much of the names is
covered, how common the words are, and whether one name is a single word. It may raise a score, but not above the cap of a rule, nor for words that are known to be other names.

- The people and the lists must come from different parts of the data. The first try used one part, and its "strangers" included Joseph Stalin and 约瑟夫·斯大林.
- Pairs of Western spelling variants (Schneider, Snyder) keep half of the score of the model for them, which was trained on pairs marked
  by people; and Arabic names are never raised.

| 500 people who are not in the list | 1.6 | 1.7 |
|---|---|---|
| False match in 1,000 / 10,000 / 100,000 names | 5 / 23 / 60% | 1 / 12 / 36% |
| Match or review | 23 / 62 / 92% | 13 / 43 / 83% |
| The other spelling is found as a match in 100,000 names, when it is there | 85.6% | 86.2% |

| Held-out pairs, wrong decisions (people only) | Pairs | 1.6 | 1.7 | False matches | Missed |
|---|---|---|---|---|---|
| Names in 66 languages | 67,808 | 3,095 | 3,159 | 250 → 166 | 2,845 → 2,993 |
| Older sets | 18,476 | 465 | 456 | 148 → 124 | 317 → 332 |
| English, one word differs | 13,302 | 1,517 | 1,470 | 933 → 790 | 584 → 680 |
| Arabic | 10,956 | 656 | 662 | 142 → 130 | 514 → 532 |

On single pairs it is therefore a trade: 18% fewer false matches, 7% more missed pairs, and about the same number of errors (5,733 and 5,747). The gain is in lists.
Two common surnames that differ by a letter lose most: 53% of the true variants match (65% before) and 37% go to review.

**Names in disguise** (`cleanup.py`, `normalize.py`, `epithets.py`)

- Letters written apart (J o h n  S m i t h, J.o.h.n) are joined where the gaps or capitals show the words. Initials stay as they are.
- Look-alike letters are replaced in both directions, by whole words too (Сох in Cyrillic letters next to a Latin word is Cox).
- Two titles with different places cap the score at 0.60: Frederick I, Duke of Austria is not Frederick I, Duke of Württemberg.
- Names are cut to 500 characters and words to 80, so that a million letters take 0.05 s; before, one Cyrillic word of 1,000 took 2 s, and time grew with the square.
- Unknown, N/A, 不详 and similar words are no name: the score is 0, also against themselves.

**Files** (`files.py`). Input that cannot be read with certainty is refused with its line; every row keeps its place in the output. The README has the details.

**Memory.** The stores of earlier results hold 10,000 entries each (up to 300,000 before). New pairs are as fast, a search takes about a tenth longer.

## Smaller, faster, and names in two scripts (version 1.6)

The data had grown to 7.75 MB and 258 MB of memory, and a search in a list compared the query with up to 1,500 names.

- **Tables hold only what the models do not know** (`tools/compact_data.py`). Most entries of the name reference pack, of the Japanese name dictionary
  and of the word lists for katakana, Hangul, Cyrillic, Arabic and Hebrew repeat what the learned spelling models say without them. An entry
  stays if the letters alone would miss it. The list of Chinese transliterations and the dictionary of the spelling models are
  complete: without them the models lose the evidence that a word is known to be *another* name (比兹利 is Beazley, so it is not Wilde).
  Words that are in no list get the most probable spelling of the model.
- **Tables are searched in place.** They stay one sorted block of bytes; a small index and a search for bytes find a line. No dictionaries are built.
- **Search.** Names are ranked by the letter groups and sound classes that they share with the query, rare ones counting more. The best 200 are compared
  roughly (Jaro-Winkler on the most probable Latin words), and the 100 most similar of them in full, except those whose words clearly do not fit.
- **Names in two scripts** were judged too strictly: 22 missed matches for each false one. Their log-odds are raised by 0.6, but not when an initial stands
  for a word, and not for Korean names in Hangul, where it found hardly more than it confused.

| | 1.5 | 1.6 |
|---|---|---|
| Data files | 7.75 MB | 3.75 MB |
| Memory after names in six scripts | 259 MB | 84 MB |
| First comparison | 0.47 s | 0.26 s |
| Comparison of two new names | 6.9 ms | 6.1 ms |
| Search in 15,000 names of all scripts | 5.2 s | 0.26 s |
| Right name among the names that a search compares (42,052 names, 1,200 queries) | 98.8% of up to 1,500 | 98.1% of 100 |

| Held-out pairs, wrong decisions | Pairs | 1.5 | 1.6 | False matches | Missed |
|---|---|---|---|---|---|
| Names in 66 languages | 67,808 | 3,353 | 3,095 | 183 → 250 | 3,170 → 2,845 |
| Older sets | 20,313 | 781 | 790 | | |
| English, one word differs | 13,302 | 1,513 | 1,517 | 934 → 933 | 579 → 584 |
| Arabic | 10,956 | 662 | 656 | | |

The first set was measured twice, before and after the exception for Korean names (3,096 and 3,095). Of 19,560 pairs of strangers without a common word
3 matched (1 in 1.5). Of the 116 language pairs 47 have a higher F1 and none lost more than a point.

Tried and left out: fitting the decision trees again on the new inputs changed little, and trees of twice the size would remove about 3% of the errors.

## Spelling variants of Western names (version 1.5)

Schneider and Snyder scored 0.55 and Koch and Cook 0.47, but Parker and Barker 0.96 and Hill and Hall 0.94. Of the surname pairs that people had
marked as different names, 42% matched. Similar letters are not the point: it matters which letters differ, and whether both names are common.

- **Learned spelling changes** (`variants.json.gz`, `tools/train_variants.py`). The places where two words differ, with their neighbours (sch > s
  before n, ei > y between consonants, c > k at the start), have weights learned from 55,700 surname and 49,100 given-name pairs which users
  of Ancestry.com marked as the same name or as another one.
- **How common both names are.** Two frequent names that look alike are mostly two names (Dixon, Nixon); a rare spelling next to a frequent one is
  mostly a variant or a slip. The first version learned that too well and rejected Reid = Reed, because the training pairs held no common variants.
  So all look-alikes among the 5,000 most frequent surnames were added, marked by pronunciation and by lists of genealogists.
- **A list of known variants**: 5,630 pairs of frequent names that sound the same in the CMU dictionary, or almost, and are listed
  by genealogists. Where people had judged such pairs, 99% of those that sound alike were marked as the same. It adds evidence and does not force a match.
  Searching a list also looks under the known variants of each word; before, John Schneider was not even compared with John Snyder in a list of 60,000 people.
- **Whole names** are weighed with 24 figures per pair. A shared first name never lifts two surnames that have nothing in common, and two names
  that are spelled differently throughout but fit (John Glenn = Con Qlenn, Azerbaijani) keep the score of the general model.
- **When it applies:** Latin letters without marks, or those of German, French, Spanish and Scandinavian names; at least two words on each side.
  Arabic names keep their own model; Pinyin, Vietnamese, Turkish and Polish spelling stays with the general one.

`use_variant_model` switches the model off.

Held-out result (13,302 pairs with one word exchanged and the rest the same; threshold 0.85; the split is by the first
word of each pair, so its second word can occur in other training pairs; measured twice, before and after the last corrections, with the same total):

| One word differs | Pairs | Wrong in 1.4 | Wrong now | False matches | Missed |
|---|---|---|---|---|---|
| Surnames, marked by people | 5,000 | 1,385 | 838 | 1,050 → 605 | 335 → 233 |
| Common surnames that look alike | 2,049 | 559 | 172 | 522 → 85 | 37 → 87 |
| Given names, marked by people | 3,983 | 669 | 480 | 233 → 223 | 436 → 257 |
| Common given names that look alike | 270 | 34 | 16 | 32 → 14 | 2 → 2 |
| Another surname or given name | 2,000 | 9 | 7 | 9 → 7 | 0 |
| **all** | 13,302 | 2,656 | 1,513 | 1,846 → 934 | 810 → 579 |

Latin names in the older held-out sets and in those of version 1.3 (17,036 pairs): 1,322 → 1,269 wrong. All general sets (67,808 pairs): 3,405 → 3,353. Older sets (20,313): 787 → 781. Arabic (10,956): 665 → 662.

**Read these numbers with care.** They were measured without the test pairs in the list of known variants; the bundled file was made again from all pairs.
The marks are those of genealogists, who look for misread and misheard names as well (Kelly = Call), so a part of the "same" pairs is not a
spelling variant, and some "different" ones are (Mackie, McKie). The common look-alikes were marked by rules, not by people, apart from those in the Ancestry data.

**What it costs, and what is left**

- Of the variants of common surnames that are not in the list 65% match and 24% go to review; before 85% matched, together with 29% of the different names.
- Names that genealogists disagree about go to review: Johnson and Johnston, Miller and Mueller, Meyer and Myers.
- Some look-alikes still match, because people often marked them as the same: Clark and Clerk, Stewart and Steward, Meyer and Mayor.
- Sean = Shawn goes to review: they sound alike, but the letters say little and both are common.
- Names whose spelling hides the sound (Featherstonehaugh = Fanshaw) are not found.
- Some companies that are not recognised as such (Sigma Group, Cigna Group) match more easily: 28 instead of 22 of the 268 pairs of that set.

**Data.** [Names](https://github.com/tfmorris/Names) (Apache 2.0), a copy of DallanQ/Names, with the pairs marked by users of Ancestry.com and lists of frequent
names. Variants confirmed at [WeRelate](https://www.werelate.org) (CC BY-SA), through the same project and [nama](https://github.com/rootsdev/nama).
Pronunciations: [CMU Pronouncing Dictionary](https://github.com/cmusphinx/cmudict), of which only the list of names that sound alike is bundled:

    Copyright (C) 1993-2015 Carnegie Mellon University. All rights reserved.

    Redistribution and use in source and binary forms, with or without
    modification, are permitted provided that the following conditions
    are met:

    1. Redistributions of source code must retain the above copyright
       notice, this list of conditions and the following disclaimer.
       The contents of this file are deemed to be source code.

    2. Redistributions in binary form must reproduce the above copyright
       notice, this list of conditions and the following disclaimer in
       the documentation and/or other materials provided with the
       distribution.

    This work was supported in part by funding from the Defense Advanced
    Research Projects Agency, the Office of Naval Research and the National
    Science Foundation of the United States of America, and by member
    companies of the Carnegie Mellon Sphinx Speech Consortium. We acknowledge
    the contributions of many volunteers to the expansion and improvement of
    this dictionary.

    THIS SOFTWARE IS PROVIDED BY CARNEGIE MELLON UNIVERSITY ``AS IS'' AND
    ANY EXPRESSED OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
    THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
    PURPOSE ARE DISCLAIMED.  IN NO EVENT SHALL CARNEGIE MELLON UNIVERSITY
    NOR ITS EMPLOYEES BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
    SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
    LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
    DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
    THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
    (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
    OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

## Arabic names in Latin letters (version 1.4)

Hussein, Husayn, Hossain and Hüseyin are one Arabic word, Hassan is another. The letters alone hardly show that, so up to 1.3 a respelled
name often fell short and a name with the same consonants often matched.

- **A dictionary in both directions** (`arabic.txt.gz`, `tools/train_arabic.py`): which Arabic words a Latin spelling stands for, with
  probabilities: 12,700 words, 24,800 spellings. Two spellings agree when they stand for the same word. Rare spellings borrow from close ones
  (Ruqayyah, Ruqaya), regional letters are exchanged (Cherif, Sherif; Djamal, Gamal), and unknown ones are read by the letter model of 1.3.
- **Names are divided into units** first: Abd al-Rahman, Abdel Rahman and Abdurrahman are one, and so are Nour el-Din and Noureddine, Abu Bakr
  and Aboubakr. Articles, bin, ibn, ben and ould are left out. German, Hungarian, Turkish, Azerbaijani … letters are read as what they stand for.
- **Weighing the evidence** (`arabic_trees.json.gz`, `tools/fit_arabic.py`): 34 figures per pair, among them the scores of the rules and of
  the general model, combined by 300 small trees. For spellings that the dictionary lacks the general model keeps a fifth of the vote.
- **When it applies:** both names are of Arabic origin (at least 0.4 on a scale of 0 to 1, from how much more frequent the words are
  among Arabic names), at least one is in Latin letters, there are no initials, and it is not one word against several. Two names in Arabic letters
  are compared as before. Caps for numbers and exchanged fathers and sons still apply; the cap for "each name has a word the other
  lacks" does not, because it held Yahya and Yehia at 0.80.

`use_arabic_model` switches the model off.

**Data.** ParaNames, with the same division of the people as in version 1.3: the dictionary from 70%, the weights from 14%, 8% for development, 8% for the
test. Names of all evaluation sets were left out. The groups are: the same person in another Latin language; Latin against Arabic letters; and
names in which every word was respelled as other people with the same Arabic word spell it. The other people are a mix of shared
words and of names with one word exchanged, often for one with the same consonants. The respelled group is therefore partly
artificial, and a few of its "different" pairs are really the same name (Ezz al-Din, Izz al-Din).

Held-out result (10,956 pairs, only totals were looked at, twice after the baseline; threshold 0.85):

| Held-out names | Pairs | Wrong in 1.3 | Wrong now | F1 in 1.3 | F1 now | False matches | Missed |
|---|---|---|---|---|---|---|---|
| English against other Latin spellings | 2,944 | 326 | 268 | 87.7% | 90.0% | 16 → 4 | 310 → 264 |
| People with the same name | 12 | 0 | 0 | 100% | 100% | 0 | 0 |
| Latin against Arabic letters | 4,000 | 124 | 88 | 96.9% | 97.8% | 32 → 9 | 92 → 79 |
| Respelled word by word | 4,000 | 848 | 309 | 80.7% | 92.4% | 544 → 123 | 304 → 186 |
| **all** | 10,956 | 1,298 | 665 | 88.2% | 93.8% | 592 → 136 | 706 → 529 |

The other held-out sets hardly changed: 3,410 → 3,405 wrong of the 67,808 pairs in every script, and 790 → 787 of the older 20,313.
Of 60,000 pairs of different people with Arabic names 9 matched in 1.3 and 1 matches now.

The bundled dictionary was made again from all names, the test names included, so these figures are for names it has not seen.

**What it costs, and what is left**

- A comparison of two new Arabic names takes about 6 ms instead of 3 ms, other new names 6.5 ms instead of 5.6 ms on average.
- Hamid is حميد or حامد: such pairs go to review. Turkish final letters are not undone: Halit is not recognised as Khalid (it goes to review).
- Of the pairs that are still missed, many differ in content: a title, a nickname, a father's name on one side, a wrong label.
- A word that is Arabic and something else as well (Halla, an Icelandic name) can bring a name here that is not Arabic. The held-out
  sets of 1.3 have 117 such uncertain Latin pairs: 14 were wrong before, 13 are now.
- Pashto and Kurdish in their own letters stay with the general model; the dictionary made them worse.

## Names in every script (version 1.3)

Up to 1.2 only Han, kana, Hangul, Cyrillic, Arabic and Hebrew had learned spellings. All other scripts were transliterated by
rules and compared as text, and two names in different scripts met in that text. Now there is one method for every pair.

- **Learned spellings for 25 scripts and for foreign Latin alphabets** (`spelling.txt.gz`, `tools/train_spelling.py`): how each
  letter or letter group of Thai, Georgian, Tamil, Greek, Ethiopic … is written in Latin letters, with probabilities, and a
  dictionary of frequent words. Polish, Czech, Vietnamese, Latvian, Azerbaijani … names have their own model (`latn`): Džordžs Klūnijs = George Clooney.
- **Two scripts that are not Latin** are compared through the likely Latin spellings of both sides (Τζορτζ Μπους = জর্জ বুশ goes through
  George Bush). Han against another script uses the Chinese model of version 1.2 in the same way. Chinese against Latin names is unchanged.
- **Words are paired freely**, so the order does not matter, and neighbours may be joined. The value of a pair is a log-likelihood
  ratio: how much better the letters are explained than by chance. Rare words are strong evidence, a shared Maria is weak.
- **Weighing the evidence** (`evidence_trees.json.gz`, `tools/fit_evidence.py`): 44 figures per pair (total value, worst word, words left
  over on each side, initials, the score of the rules …) are combined by 400 small decision trees in plain Python. Even odds
  are the match threshold; the caps for conflicts, numbers and exchanged fathers and sons still apply.
- **Hard counter-examples.** Different people with one word in common, near-sounding names, and random strangers which an earlier
  version found alike (12,735 of 461,157 random pairs). Without the last group strangers matched three to four times as often.
- **Wrong labels.** Wikidata lists maiden names, stage names and pen names. Pairs in which a word on each side has nothing to do
  with the other name were not used as examples of the same person, or the model learns that a first name is enough.
- **Pinyin** syllables are never treated as spelling variants: Ma and Mao, Deng and Ding stay two surnames.
- **Han against Han** compares simplified, traditional and Japanese forms (福沢 = 福澤); another surname is capped at 0.50 (`other_surname_cap`).
- **Search** uses the most likely Latin spellings of every word as keys.
- **Bugs fixed:** a one-word alias (Jack) matched everybody called Jack; Korean "-bin" was removed as a particle; a comma in Arabic, Burmese or
  Chinese writing was not seen as one; Thai titles, Tibetan lineage words and Greek numerals (Β΄) counted as names.

`use_evidence_model` switches the model off.

**Data.** [ParaNames](https://github.com/bltlab/paranames) v2024.05.07.0: names of people from Wikidata (CC0) in over 400 languages
(Sälevä and Lignos, LREC-COLING 2024). People were divided by a hash of their Wikidata number: 70% for the spellings, 14% to weigh
the evidence, 8% for development, 8% for the test below. All names of the older test sets were left out as well. The development halves of the
older test sets were also used to weigh the evidence. Half of the pairs are different people: a third
of those have the same surname, a third the same first name, a sixth a surname that sounds similar; the rest are random. Names spelled
exactly as in English were left out.

Held-out result (67,808 pairs, only totals were looked at, three times during the work; threshold 0.85):

| Held-out names | Pairs | Wrong in 1.2 | Wrong now | F1 in 1.2 | F1 now | False matches |
|---|---|---|---|---|---|---|
| Other scripts against Latin | 24,226 | 3,253 | 1,037 | 84.6% | 95.6% | 87 → 77 |
| Foreign Latin alphabets against English | 14,400 | 2,038 | 1,074 | 83.6% | 92.0% | 40 → 33 |
| Two scripts that are not Latin | 29,182 | 4,088 | 1,299 | 83.8% | 95.4% | 99 → 72 |
| **all** | 67,808 | 9,379 | 3,410 | 84.1% | 94.7% | 226 → 182 |

Precision rose from 99.1% to 99.4%, recall from 73.0% to 90.5%. No language group got worse.

**Other scripts against Latin** (F1 in % in 1.2 → now): Odia 94→99, Hebrew 97→99, Tajik 97→98, Egyptian Arabic 97→98, Gujarati 95→98, Arabic 97→98, Russian 97→98, Korean 95→98, Telugu 94→98, Persian 91→98, Tamil 93→97, Malayalam 92→97, Bengali 88→97, Armenian 81→97, Kannada 90→97, Ukrainian 95→97, Japanese kanji 97→97, Marathi 86→96, Bulgarian 91→96, Kazakh 95→96, Urdu 83→96, Japanese kana 96→96, Punjabi 89→96, Nepali 89→96, Serbian 90→96, Hindi 89→96, Assamese 52→96, Mongolian 92→95, Macedonian 91→95, Chinese 95→95, Greek 60→95, Georgian 71→95, Pashto 83→94, Belarusian 89→93, Sinhala 56→93, Thai 25→92, Lao 22→91, Tibetan 8→90, Sorani Kurdish 62→90, Khmer 28→90, Yiddish 87→89, Amharic 74→89, Burmese 1→84.

**Foreign Latin alphabets against English** (F1 in % in 1.2 → now): Albanian 98→98, Dutch 91→96, German 91→95, Slovene 93→94, Slovak 85→93, Indonesian 86→93, Lithuanian 70→93, French 87→93, Finnish 89→93, Polish 89→93, Hungarian 87→93, Spanish 87→92, Estonian 88→92, Azerbaijani 79→92, Latvian 57→92, Czech 85→92, Turkish 85→92, Croatian 85→91, Romanian 87→91, Swahili 81→90, Welsh 85→88, Esperanto 73→87, Vietnamese 73→86, Latin 58→84.

**Two scripts that are not Latin** (F1 in % in 1.2 → now): Russian – Armenian 95→99, Arabic – Bengali 94→98, Hindi – Bengali 93→98, Russian – Georgian 91→98, Russian – Bengali 95→98, Armenian – Georgian 78→98, Kannada – Telugu 96→98, Russian – Japanese kana 95→97, Korean – Japanese kana 87→97, Arabic – Persian 94→97, Russian – Korean 89→97, Russian – Ukrainian 97→97, Hindi – Telugu 94→97, Hebrew – Korean 81→97, Hindi – Tamil 83→97, Tamil – Malayalam 84→97, Hindi – Punjabi 91→97, Greek – Armenian 56→97, Arabic – Korean 84→97, Russian – Kazakh 94→96, Arabic – Hebrew 93→96, Bengali – Tamil 82→96, Russian – Persian 93→96, Russian – Arabic 95→96, Bengali – Assamese 54→96, Russian – Serbian 93→96, Tamil – Telugu 86→96, Arabic – Hindi 89→96, Russian – Hebrew 95→96, Russian – Hindi 85→95, Hindi – Urdu 74→95, Russian – Chinese 90→95, Arabic – Urdu 92→95, Persian – Hebrew 89→95, Arabic – Japanese kana 87→95, Hindi – Marathi 92→95, Korean – Japanese kanji 90→94, Hebrew – Greek 71→94, Russian – Greek 63→93, Arabic – Greek 61→93, Japanese kana – Thai 46→93, Chinese – Korean 79→93, Arabic – Chinese 82→92, Chinese – Japanese kana 86→92, Chinese – Hindi 76→92, Korean – Thai 22→91, Chinese – Japanese kanji 61→90, Hebrew – Chinese 79→90, Chinese – Thai 35→87.

On the older held-out sets (20,313 pairs, listed below) wrong decisions fell from 918 to 790: false matches from 193 to 165, missed pairs
from 725 to 625. The gain is largest for Korean (F1 94.1% to 96.7%), Japanese (95.3% to 96.6%), katakana (95.9% to 96.8%) and the former
Soviet Union (97.8% to 98.6%). Chinese against Latin names did not change.

**What it costs, and what is left**

- A comparison of two new names takes about 6 ms (2.5 ms before), one name against many about 1.8 ms (0.7 ms).
- Against 1,500 random strangers a name in another language now has 0.06 false matches; version 1.2 had none in the same check.
- Karasevich and Kutsevich end alike. For Cyrillic names such pairs go to review when some letters do not fit at all (`other_root_cap`).
  That costs about 1% of the recall there. Сахарова and Bocharova still match, and so do Korean names one sound apart (김원일, Kim Hong-il).
- Of the pairs that are still missed, many share no word at all: stage names, married names, pen names, translated titles, wrong labels.
- Burmese, Lao, Khmer, Amharic and Sinhala were learned from only 400 to a few thousand names. Vietnamese and Latin names are often translated,
  not transliterated. These groups are the weakest.

## Chinese names (version 1.2)

Up to 1.1 a Chinese name was turned into one Pinyin or Cantonese reading and compared as text. Now every character has its own
learned list of Latin spellings with probabilities: 陈 is chen (61%), chan (28%), tran, tan, jin or chin.

- **Learned spellings** (`chinese.txt.gz`, `tools/train_chinese.py`). Characters are aligned with the letters of 129,000 Wikidata
  names. One table is for East Asian names (3,300 characters), one for transliterated Western words (1,500). Characters that
  share a reading support each other, so rare ones are not learned from a single name. The value of an alignment is a log-likelihood ratio:
  how much better the characters explain the letters than chance does. `namematch match` prints it per character.
- **Weighing the evidence** (`chinese_trees.json.gz`, `tools/fit_chinese.py`). The former score, both alignments and the fit of
  the first and last words are combined by 400 small decision trees, fitted on 30,000 pairs of names the spellings were not
  learned from, and on 56,500 random unrelated pairs. Even odds are the match threshold. Everything is evaluated in plain Python.
- **Surname only.** When nothing links the given names, the score is capped at 0.60 (`surname_only_cap`).
- **Titles** in Chinese (皇后, 公主, 第一代…公爵) are recognised like the Western ones.
- **Search** uses the learned spellings as keys. Of 877 test names the search never offered 12 for scoring before, 2 now.
- **Bug fixed:** the surnames Ong and Ngo (also Pao, Sha, Zao, Doo …) were taken for company forms, so such people were compared
  as companies. They now count only when written in capitals in mixed text (PAO Rosneft).

`use_chinese_model` switches the model off. Measured on 10,000 held-out pairs. Both versions were run with a Han
dictionary retrained without any evaluation name, as the bundled one knows some of them:

| Second half (10,000 pairs) | F1 in 1.1 | F1 now | False matches | Missed |
|---|---|---|---|---|
| Western names | 89.5% | 94.5% | 290 → 158 | 345 → 180 |
| Pinyin | 98.4% | 99.9% | 0 → 0 | 15 → 1 |
| Short names, other spellings (Cantonese, Hokkien, Wade-Giles, Korean, Japanese, Vietnamese) | 71.1% | 80.7% | 72 → 98 | 571 → 374 |
| other | 90.0% | 92.8% | 3 → 5 | 17 → 10 |
| **all** | **86.1%** | **91.5%** | **365 → 261** | **948 → 565** |

422 true pairs were gained and 39 lost, 32 of them to review. A search compares one name with many strangers: against 1,500 random
other names a short Chinese name has 0.56 false matches (0.73 before), a Western one 0.68 (0.56 before). Western names with the
same first name and another surname match wrongly in 0.8% of the cases (4.0% before). A comparison still takes about 3 ms.

What is left: on the first half, 38% of the missed pairs share nothing but the surname, or not even that (stage names, English first names,
wrong labels), and 37% are in review. Namesakes with the same sound (李伟, 李薇) cannot be told apart from Latin letters.

Tried and dropped: adding 112,000 Japanese names to the training did not help.

## Improvements after the port

The figures in this section are those of version 1.1.


The port was measured on 42,595 labelled pairs and changed where it failed. Every data set was split in two halves by a hash of
the Latin name. Errors were read and settings chosen on the first half only; for the second half only totals were looked
at, several times during the work. No name of either half was used to train the new models. The app's own Han, katakana and
Hangul dictionaries and its name pack may contain some of them; both columns below use those, so it does not explain the gain. Threshold 0.85 throughout; figures are for the second half (20,313 pairs):

| Held-out set | Pairs | F1 before | F1 now |
|---|---|---|---|
| Hebrew | 1,600 | 49.4% | 97.4% |
| Arabic | 1,600 | 69.2% | 97.7% |
| Chinese | 1,600 | 82.1% | 87.6% |
| Korean | 1,600 | 87.7% | 94.1% |
| Japanese (all scripts) | 1,600 | 93.4% | 94.5% |
| Katakana | 1,600 | 93.5% | 95.9% |
| Russian | 1,600 | 93.7% | 98.5% |
| Eight languages of the former Soviet Union (tamga, Wikidata) | 2,720 | 95.5% | 97.8% |
| OFAC people | 1,158 | 97.8% | 97.9% |
| OFAC organisations | 1,200 | 73.1% | 86.5% |
| tamga people | 2,196 | 98.0% | 98.0% |
| tamga organisations (positives only) | 353 | 66.5% | 79.9% |
| OpenSanctions name_bench, people | 278 | 76.6% | 84.7% |
| OpenSanctions name_bench, other | 284 | 72.0% | 77.6% |
| synthetic, seed 77 | 924 | 96.3% | 96.4% |
| **all pairs: wrong decisions** | 20,313 | **2,222 (10.9%)** | **977 (4.8%)** |

Over all pairs recall rose from 78.3% to 91.7%; precision stayed the same (97.7% and 97.8%). The first six sets have 700 name
pairs from Wikidata labels and 900 negatives (same surname, same given name, random) each.

What changed, and what it is worth on the held-out half (wrong decisions if only that part is switched off):

| Change | Setting | Without it |
|---|---|---|
| Learned letter model for Arabic, Hebrew and Cyrillic | `use_letter_model` | 1,500 |
| Learned word dictionary for the same scripts (69,000 words) | `use_letter_dictionary` | 1,031 |
| Regnal numbers, noble titles, epithets | `use_epithets` | 1,040 |
| Conflicts: a different word on each side, X bin Y against Y bin X, different numbers | `use_conflicts` | 1,013 |
| Chinese names in Korean reading | `use_sino_korean` | 1,003 |
| Japanese names in simplified or old characters | `use_kanji_variants` | 987 |
| Organisations by meaning, all settings `organisation_*` | – | not separable |

- **Learned transliteration.** Expectation-maximisation aligns 1 or 2 native letters with up to 4 Latin letters. A pair of
  words is scored by the log-likelihood ratio "this word explains these letters" against "letters by chance", which beat the
  former relative likelihood in every script. The mean per letter hides one wrong syllable in a long word, so the worst
  contiguous stretch counts as well. The same model replaced the one for Han, katakana and Hangul. Training pairs in a
  different word order (Hungarian, Japanese, Korean) are rearranged after a first round; in Hangul that cut the
  unusable pairs from 9,282 to 3,793.
- **Hangul.** Chinese names in Korean reading (사마상여 = Sima Xiangru) or by sound without a space (루쉰 = Lu Xun). They are only
  compared with names in Pinyin, otherwise they cause false matches among Korean names.
- **Azerbaijani and Uzbek Latin** (Cəfərov = Jafarov, Xolmatov = Kholmatov).
- **Organisations.** 3,100 words with their meaning in many languages (rigour) plus beginnings of Slavic words; misspelt and
  transliterated Russian legal forms; partial acronyms; numbers; joined words; Chinese, Japanese and Korean names cut at known
  words. Names in two languages have their own operating point.
- **Search keys** include the most probable Latin spellings of unseen native words.
- **Errors found on the way:** 金 as a Korean surname was read Geum instead of Kim; names such as Robert Plant were compared as
  companies because of the word "plant"; numbers formed a script group of their own, so "Yard No. 455 Iran Marine" equalled
  "Yard No. 9918779 Zvezda".

Tried and dropped because they did not reduce errors: a cap for two established names that only look alike (Michael /
Michelle), and a lower model score when the dictionary knows other spellings of the native word.

Of 800 pairs scored by the original app, 6 now get another decision; they are listed in `tests/test_matching.py`.

Limits of these figures: Wikidata labels contain errors, and some positives cannot be recognised by name (stage names, married
names, translated company names), so the remaining 4.8% are not all mistakes of the matcher. The halves share the common
words of names, as real data would. The name_bench sets are small, and their labels treat one-letter differences in both ways.

## What the port changes

This describes the first version of the port, before the improvements above.

The engine was compared with the original JavaScript on 10,208 pairs, and on 1,411 pairs with each of its 27 switches
turned off. Scores are identical (to 1e-9) except where the original has one of these errors:

| Original behaviour | Now |
|---|---|
| A Hangul first word was romanised by its first syllable only (데니스 became "de") | the whole word is used |
| Comparing Vietnamese names deleted the surname from the cached parse, so later results depended on earlier calls | parsed names are never modified |
| Cached token scores ignored the weights of alternative readings, so results could depend on call order | the cache key includes them |
| Kannada, Telugu and other scripts were all called "Other" when a name mixed them | each script is recognised |
| "García Lopez, Maria" was also tried with "García" as the only surname, and "John Smith, Jr." was read as family name first | the position of the comma decides; suffixes are removed first |
| A foreign name in Han characters with a hyphen lost its Cantonese reading | it is kept |
| Arabic vowel signs and Cyrillic stress marks were kept | they are removed |
| Only one suffix was removed ("John Smith, MBA, PhD") | all are |
| A name made only of title words ("Tun Tun") became empty | it is kept |

On the bundled test sets at the default settings these corrections leave accuracy unchanged:

| Set | Pairs | Precision | Recall | F1 | ROC-AUC |
|---|---|---|---|---|---|
| synthetic, seed 42 | 928 | 94.5% | 98.8% | 96.6% | 0.984 |
| tamga sample | 600 | 97.9% | 97.9% | 97.9% | 0.995 |
| Wikidata sample | 1,969 | 94.7% | 93.4% | 94.0% | 0.983 |

Other differences:

- The meta-classifier is fitted with Newton's method, which reaches the optimum, instead of a fixed number of gradient
  steps. It can be saved and loaded.
- API keys are read from environment variables; servers that need no key work too. Requests time out and are retried.
  LLM verdicts can be cached on disk, and every call can be appended to an audit file.
- Only the first 64 words of a name are used, which is noted in the result, so garbage input cannot take minutes.
- Bootstrap, calibration split and classifier split use Python's random generator, so their figures differ slightly from
  the app's. The synthetic set and the synthetic name lists are identical for a given seed.
- The LLM and embedding clients were tested against a mock server only, not against a live model.

# Build log of the original app

## Priority 1 — four-stage core pipeline

| Spec item | What this app does | Status |
|---|---|---|
| Stage 1: NFKC, locale-aware lowercase, strip titles and punctuation | `String.normalize('NFKC')`, `toLocaleLowerCase('tr')` when Turkish dotted/dotless letters appear, regex lists of titles and suffixes (Mr, Dr, Datuk, Tan Sri, Haji, 先生, الدكتور, Jr, PhD…), Malay/Arabic patronymic particles (bin, binti, a/l…), diacritic folding per script (Latin, Greek, Arabic harakat, Hebrew niqqud), bracketed text kept as an alias candidate. | Implemented |
| Stage 1: script detection with `unicodedata` or `rigour` | Unicode property escapes (`\p{Script=Han}` etc.) over 18 scripts, per-character counts, primary script, mixed-script detection. Mixed names such as "王伟 Wang Wei" are split into script groups and scored as separate variants. | Alternative: `unicodedata`/`rigour` replaced by the browser's built-in Unicode tables |
| Stage 2: surname-aware Hanyu Pinyin (`pypinyin`) | A toneless character table for all 20,992 basic CJK characters, generated offline with pypinyin 0.55, plus about 90 surname-mode overrides (单 Shan, 曾 Zeng, 区 Ou, 仇 Qiu, 覃 Qin, 解 Xie, 万俟 Moqi …), about 36 compound-surname forms (simplified and traditional) and traditional-to-simplified folding (OpenCC). Surname is split from given name before transliteration; foreign names with "·" skip surname mode. | Alternative: baked-in table, not the live library. Polyphonic characters in given names use the default reading only (no phrase-level disambiguation) |
| Stage 2: secondary Jyutping / Cantonese candidate for SE Asian and Hong Kong names | Character-level Jyutping table (generated with ToJyutping), converted to Hong Kong-style spelling (zoeng → cheung, daai → tai). A hand-curated table of about 220 surname characters adds Cantonese, Hokkien, Hakka and Wade-Giles spellings (陈 → Chan / Tan / Chin; 黄 → Wong / Ng / Ooi). These become weighted alternative readings of each token (weight 0.96–0.97). | Alternative: character-level, so context-dependent Cantonese readings are not resolved. Hokkien and Hakka given names are only covered through the dialect-fold rule, not a full dictionary |
| Stage 2: ICU transliteration (`PyICU` / `anyascii`) for other scripts | A table of 4,879 code points generated with anyascii (Cyrillic, Greek, Arabic, Hebrew, Armenian, Georgian, Indic scripts, Thai, Lao, Tibetan, Myanmar, Khmer, Ethiopic, kana, Latin extended). Hangul uses the Revised Romanization algorithm with a 80-surname table because anyascii's Hangul output is unusable for matching. | Alternative: precomputed anyascii table, not live ICU |
| (extra) Arabic and Hebrew drop short vowels, so letter-by-letter transliteration gives "mhmd" for Muhammad | A curated lexicon of about 120 common Arabic, Cyrillic, Greek and Hebrew names maps native tokens to conventional Latin spellings (محمد → Muhammad / Mohammed / Mohamed), plus a consonant-skeleton comparison for tokens from abjad scripts. | Alternative flagged: a real vowelisation model (e.g. a trained transliterator) is not available offline. Names outside the lexicon match only by skeleton |
| Japanese kanji names | Kana is romanised. Kanji falls back to Mandarin readings and a warning is shown in Stage 2. | Not implemented: needs a morphological analyser (MeCab, kuromoji) and a large dictionary |
| Stage 3: tokenise; concatenated vs split syllables (Weiming vs Wei Ming) | Each side tries three given-name variants (as written, joined, syllable-split by dynamic programming about 1,000 Pinyin and Cantonese syllables) and keeps the best pairing. Hyphens split tokens; prefix particles (al-, van, von…) are merged into the surname. | Implemented |
| Stage 3: Monge-Elkan with Jaro-Winkler via `rapidfuzz` | Own JavaScript Jaro-Winkler, checked against rapidfuzz 4.0 (identical to 1e-9 on 324 test pairs). Default aggregation is a one-to-one constrained Monge-Elkan so that "Wei Wei" cannot match "Wei Ming" by reusing one token; classic many-to-one Monge-Elkan is selectable in Settings. Jaro-Winkler is raised to a power (default 6) because short tokens such as wei/mei score about 0.78 raw, and two different valid Pinyin syllables are capped at 0.55. | Alternative: JS port of rapidfuzz's metric. Two deliberate additions (the power calibration and the syllable cap) are not in the spec: they exist to keep hard negatives like Li Wei / Li Mei apart |
| Stage 3: initial rule (0.85–0.90) | A one-letter token matches the prefix of a full token at 0.88 (given names) or 0.70 (surnames, to limit false positives). | Implemented |
| Stage 3: nickname rule with `carltonnorthern/nicknames` or `rigour.names` | The carltonnorthern/nicknames CSV is embedded (1,230 names, undirected links) and direct links score 0.92. rigour's person-name classes are used through the separate name reference pack (see round 2). | Implemented (nicknames dataset) |
| Stage 3: phonetic fallback — Double Metaphone or Beider-Morse | Double Metaphone (npm `double-metaphone`, MIT) for Latin tokens of 4+ letters with Jaro-Winkler ≥ 0.80, scored 0.86. Additionally a "dialect-fold" key collapses Pinyin, Wade-Giles, Cantonese, Hokkien and Slavic spellings. | Alternative: Beider-Morse Phonetic Matching is **not implemented**. Its rule files are several MB and no maintained JavaScript port is small enough to inline. Double Metaphone plus the dialect-fold and skeleton keys cover the common cases |
| Stage 4: 60% surname / 40% given, threshold near 0.85 calibrated on a labelled set | Weights and threshold are editable. The Evaluate tab sweeps thresholds, and a calibration step grid-searches the Jaro-Winkler power and the threshold on half of the labelled pairs and reports the held-out half. Extras: name-order swap penalty (0.96), missing-component credit (0.30), surname veto, and a cap of 0.80 for pairs that differ only by homophonous Han characters (王伟 vs 王玮). | Implemented |

## Priority 2 — cross-script embedding channel

| Spec item | What this app does | Status |
|---|---|---|
| Local BGE-M3 (or Symphonym) as a parallel channel | BGE-M3 is about 2.2 GB and needs an inference runtime, which cannot ship inside a standalone page. Built instead: (a) a local hashed phonetic n-gram embedding (384 dimensions) over transliteration, dialect-fold, Double Metaphone and skeleton forms, so it works across scripts with no download; (b) an adapter that calls a real BGE-M3 you run yourself (Ollama `/api/embed` or any OpenAI-compatible `/embeddings` server such as TEI or vLLM) and adds its cosine as a feature. | Alternative: local hashed embedding by default. The BGE-M3 adapter is written but **not tested against a live server** in the build sandbox. Symphonym is not packaged for the browser and was not used |
| Logistic regression or gradient-boosted meta-classifier on labelled pairs | Logistic regression with standardised features and L2 regularisation, trained in the browser on a 70/30 split, with feature weights shown. | Alternative: logistic regression only. Gradient boosting is not included |

## Priority 3 — LLM reranker for grey-zone pairs

| Spec item | What this app does | Status |
|---|---|---|
| Route 0.65–0.85 pairs to a structured-output LLM | OpenAI-compatible chat endpoint with JSON output (`match \| no_match \| uncertain`, confidence, reason). Exact matches and surname-conflict pairs never reach it; its verdict is applied only when confidence is at or above a minimum. | Alternative: no model is bundled and none is called unless you add an endpoint and key in Settings. The call path is **not tested against a live LLM** in the build sandbox; browser calls also expose the key, so use a throw-away key or a proxy |
| (extra) Working offline behaviour | A deterministic rule adjudicator (surname agreement plus explained given-name tokens) stands in so the grey-zone flow can be exercised and evaluated. It is labelled as a rule adjudicator everywhere it appears and is not an LLM. | Stand-in |

## Priority 4 — evaluation and scaling

| Spec item | What this app does | Status |
|---|---|---|
| Golden set of 500–1,000 labelled pairs by category; P/R/F1 per category | A seeded generator produces about 930 pairs: exact, pinyin/dialect variants (Han↔Pinyin, Han↔Cantonese, Han↔Hokkien, Wade-Giles, split/concatenated), swapped order, initials, nicknames, cross-script, typos, missing middle names, plus hard negatives (Li Wei / Li Mei), homophones, conflicting initials, random and cross-script negatives. You can also import and export CSV. | Alternative: the set is **synthetic**, produced with the same data tables the matcher uses, so scores are optimistic. Import human-labelled pairs for any real accuracy claim |
| Splink (Fellegi-Sunter + DuckDB blocking) or FAISS index for more than 10,000 names | An in-browser inverted index with phonetic blocking keys limits full scoring to a candidate shortlist. The Screen tab benchmarks it against brute force and reports speed-up and top-10 recall. | Alternative: Splink, DuckDB and FAISS need Python or native code. For production lists beyond roughly 50,000 names, run the same pipeline server-side behind Splink blocking rules or a FAISS index over the embedding vectors |

## Review round 2 — weaknesses found and what changed

The first version was checked against its own synthetic golden set, which is circular. This round ran it against an independent, open, human-curated benchmark ([tamga-benchmark](https://github.com/alibek-git/tamga-benchmark), 4,404 person pairs, Cyrillic and Central-Asian names, CC BY 4.0) and fixed what failed. Numbers below are on all 4,404 person pairs, default settings, threshold 0.85.

| Weakness found | Evidence | Change | Status |
|---|---|---|---|
| Cyrillic had one romanisation only; real data mixes BGN, ISO 9, GOST, Ukrainian, Belarusian, Kazakh and Uzbek systems | Recall 0.62–0.78 on ad-hoc, scholarly and Uzbek-apostrophe slices | Each Cyrillic token carries up to 48 alternate readings (я → ya/ia/ja, х → kh/h/x, -ий → y/iy/ii, ў → u/w/o, ғ → gh/g …), a Slavic cross-system fold, and about 60 East-Slavic given-name equivalence groups (Vladimir / Volodymyr / Uladzimir) | Implemented |
| Patronymics were treated as surnames or given names | Ivanovich vs Romanovich scored 0.98; a dropped patronymic cost recall | Patronymics (-ovich, -ovna, -ovych, -avich, -auna, Turkic ugli / kyzy) are set aside; two different ones cap the pair at 0.78; a one-sided patronymic is ignored. In two-token names a final -evich may be a real surname, so both readings are scored and the surname reading must agree | Implemented |
| No curated name knowledge; everything was spelling similarity | Mohamed / Muhammad, Khaled / Khalid and Cyrillic ↔ Latin variants only matched by chance | Name reference pack built from [rigour](https://github.com/opensanctions/rigour) person names (Wikidata-derived, MIT): 157,085 equivalence classes, 559,787 spellings, gzip + base64 inside the page, indexed in a typed-array hash table in the browser. Two tokens in the same class score 0.95. Disabled for Chinese and Korean tokens and for two different Pinyin syllables because classes there are noisy (Wei / Mei, Hong / Hang) | Implemented (needs a browser with DecompressionStream) |
| Latin look-alike letters inside Cyrillic words | 236 OFAC Cyrillic variants contain Latin homoglyphs (per the benchmark authors) | Per-token repair to the dominant script, recorded in the Stage 1 trace | Implemented (small effect) |
| Organisations were scored as people | 698 organisation pairs in the benchmark; surname / given roles meaningless | Organisation mode: legal forms stripped (1,700 aliases from rigour plus transliterated Russian forms), generic words down-weighted, symmetric weighted token match, acronym rule, small Russian → English glossary. Auto-detected, or forced in Settings | Partly: 49% recall at 0.85 on benchmark organisation pairs, because most are translations (Трубный завод = Pipe Plant) rather than transliterations. The benchmark has no organisation negatives, so organisation precision is unmeasured |
| Evaluation was synthetic and threshold-only | Same author wrote matcher and test set; no intervals | Bundled 600-pair real sample, JSONL import, ROC-AUC, recall at 1% and 5% false-positive rate, Wilson and bootstrap intervals, mixed-label categories | Implemented |
| LLM reranker was not reproducible or auditable | Determinism and audit trail are the main objections to LLM matching in screening | Temperature 0 with a fixed seed, versioned prompt, names passed only as JSON data with an explicit instruction not to follow them, identical pairs cached, every call logged (timestamp, model, endpoint, prompt and input fingerprints, decision) and exportable | Implemented; still tested only against a mock endpoint |

Measured effect on the 4,404 person pairs (default threshold 0.85): precision 94.9% → 98.1%, recall 85.6% → 96.0%, F1 0.900 → 0.970; ROC-AUC 0.975 → 0.990; recall at 1% false-positive rate 0.81 → 0.95. Switching each feature off alone costs: Slavic alternates and name equivalents 0.032 F1 at 0.85 (most important), patronymic handling 0.020, name pack 0.003. The synthetic set is unchanged (F1 0.969 → 0.970), so there was no regression.

**Read these numbers with care.** The rules were designed after reading failures on this same benchmark, so the figures are tuned, not held-out. Treat them as evidence that the fixes address real phenomena, not as a prediction for your data. Some benchmark labels are also questionable (for example a pair of unrelated names labelled as the same entity), which caps the achievable score.

For reference, the benchmark authors report on their hard slice a deterministic OpenSanctions-style matcher at max-F1 0.852, LaBSE embeddings at 0.786 and a frontier LLM judge at 0.986; our slice excludes organisations, so the figures are not directly comparable.

## Review round 3 — the weak scripts

Round 2 listed Japanese kanji, Korean, Vietnamese, Indic scripts and Latin-to-Latin Slavic variants as weak. This round measured them on a held-out set, then added a script-specific route for each. Test data: Wikidata person labels (CC0), the native-script label against the English label of the same person, split by a hash of the Wikidata ID. Rules were tuned on the first half only; the figures below are the second half (about 1,300 to 3,900 pairs per language: positives plus random, same-surname and same-given-name negatives). Default threshold 0.85.

| Script | F1 before | AUC before | F1 now | AUC now |
|---|---|---|---|---|
| Japanese (kanji) | 0.005 | 0.585 | 0.915 | 0.976 |
| Japanese (katakana foreign names) | 0.050 | 0.840 | 0.623 | 0.942 |
| Korean | 0.909 | 0.945 | 0.940 | 0.960 |
| Vietnamese | 0.905 | 0.968 | 0.927 | 0.969 |
| Hindi | 0.690 | 0.952 | 0.946 | 0.985 |
| Marathi | 0.660 | 0.940 | 0.933 | 0.979 |
| Gujarati | 0.604 | 0.951 | 0.944 | 0.986 |
| Punjabi (Gurmukhi) | 0.612 | 0.946 | 0.915 | 0.981 |
| Bengali (Bangladesh) | 0.784 | 0.950 | 0.891 | 0.975 |
| Tamil | 0.450 | 0.881 | 0.866 | 0.967 |
| Telugu | 0.607 | 0.940 | 0.922 | 0.981 |
| Malayalam | 0.581 | 0.937 | 0.894 | 0.976 |
| Kannada | 0.509 | 0.931 | 0.916 | 0.978 |

"Before" is the round-2 build, unchanged. A 120-pair sample of each test half ships in the app (Evaluation tab, "Run weak-scripts sample").

| Weakness | Change | Status |
|---|---|---|
| Japanese kanji names scored as Chinese Pinyin (山田太郎 vs Yamada Taro was near 0) | Han-only strings get extra Japanese variants. A surname\|given split uses the JMnedict surname and given-name entries ([EDRDG, CC BY-SA](http://ftp.edrdg.org/pub/Nihongo/JMnedict.xml.gz)) with a length prior; kanji not in the dictionary fall back to Unihan on/kun readings ([UAX #38](https://www.unicode.org/reports/tr38/tr38-36.html)). Kana use proper Hepburn, then a Japanese fold key (long vowels, n/m, ou/oo, wo/o, ji/zi). Mixed kanji and kana (佐久間レイ) is handled. The data is a lazy 1.7 MB gzip pack decoded after page load. | Alternative: dictionary readings, not a morphological analyser (no MeCab/Sudachi) |
| Japanese katakana foreign names (ジョン・スミス vs John Smith) | Middle dot (・) is a separator; a loan-name skeleton fold (l=r, v=b, th=s, vowels dropped, one-edit tolerance) is used. | Partial: recall 45% at 0.85 |
| Korean: Yi/Lee/Rhee/Chun/Woo variants, Hanja | Extended surname table, initial-sound law (리/류, 노/로), Hangul to Revised Romanization plus a Korean fold key (eo/o, eu/u, k/g, p/b, t/d, oo/u, ee/i), and Hanja to Hangul via the Unihan kHangul field. | Implemented |
| Vietnamese: diacritic-dropped and Western-order names, Han characters | Surname weight 0.18–0.28, optional middle name, given name taken as the last syllable and weighted heaviest; Western-order rotation; Hán-Việt readings from Unihan kVietnamese for Han input. Rule only fires when the first token is a common Vietnamese surname with a Vietnamese middle token or diacritics, so Korean Han or Do are not caught. | Implemented |
| Indic scripts (9 scripts) were transliterated by a generic table: no schwa deletion, no nasal rules, no aspirate or voicing tolerance | New Brahmic transliterator for Devanagari, Bengali, Gurmukhi, Gujarati, Odia, Telugu, Kannada, Malayalam and a separate Tamil table. Schwa deletion for the northern scripts ([Hindi-to-English name variation](https://aclanthology.org/W09-3407.pdf), [Hindi/Marathi rules](https://aclanthology.org/C12-3014.pdf)) with a full-schwa alternate, homorganic nasals, letter-name initials (ए के = A K), honorific dropping, and an Indic fold key (aa/ee/oo, aspirates, v/w, sh/s, final -a, ngh, jn/gy). Tamil has no voicing or aspiration contrast, so it also compares consonant skeletons (Desai = தேசாய்). | Implemented; Tamil needs a lower threshold |
| Latin-to-Latin Slavic variants (Kowalczyk vs Kovalchuk) | Fold for cz→ch, sz→sh, rz→zh, initial j→y, -uk/-yk/-ik and -ski/-sky, gated to tokens of five letters or more, score 0.88. Kowalczyk≈Kovalchuk 0.88, Jankowski≈Yankovsky 0.88. | Partial: no Beider-Morse; Wojciechowski vs Voitsekhovsky still 0.27 |
| Wei Ming vs Weiming scored 0.56 | Joined-token hypothesis (0.98 penalty) and a 0.88 penalty when the surname\|given boundary shifts. Initials alone can no longer exceed 0.8. | Implemented |

Regression check: tamga-benchmark (4,404 pairs) max-F1 0.9716 → 0.9716, AUC 0.990 → 0.990; the synthetic golden set moved F1 0.970 → 0.968 at 0.85.

**Read these numbers with care.** Wikidata labels are noisy: the English label can be a saint name, an alias, a stage name or a longer form (Akbar Ali vs Akbar Ali Khan), and in Bangladesh different people share identical names, which inflates false positives for Bengali (recall at 1% false-positive rate is 0.30). Optimal thresholds are lower than 0.85 for the Indic scripts (about 0.69–0.78; Tamil 0.69), so set the threshold per script where you can. Irregular readings (nanori such as 岸本斉史 = Masashi), band-name abbreviations and translated names are still missed. JMnedict partly derives from Wikipedia, so some leakage into the test is possible. Beider-Morse, MeCab and ICU are not implemented. The OpenSanctions Pairs dataset ([docs](https://www.opensanctions.org/docs/opensource/pairs/)) would be the right independent check for these scripts but is gated, so it was not used.

## Review round 4 — false negatives reported from an evaluation run

Three pairs from a user-supplied labelled set were scored below 0.85. Each had a different cause, and each now has a general rule with its own switch in Settings.

| Pair | Score before | Cause | Change | Score now |
|---|---|---|---|---|
| HENDRO PURNOMO \| HENDRA (Partial Name Matching) | 0.636 | A single-token name was treated as a name with a missing component (credit 0.30), so even an exact mononym match against a full name capped at 0.72. Hendro and Hendra also differ by the Javanese a/o vowel shift. | Partial-name rule: a single Latin-script token is compared with every token of the other name and the result is multiplied by 0.92 for the unmatched remainder. Indonesian/Javanese fold: pre-1972 spellings (oe, dj, tj, sj) and a final -o / -a shift (Hendra / Hendro, Purnama / Purnomo, Wibawa / Wibowo), score 0.93. | 0.856 |
| Shaled Qadomi \| Khaled Qaddoumi (Spelling Variation) | 0.737 | The surname already matched (0.90) but Shaled and Khaled differ only in the onset, and string similarity gave 0.49. | Onset-confusion rule: kh, sh and ch are interchangeable at the start of a token when the rest of the token (four letters or more) is identical, score 0.86. | 0.884 |
| YENNY YULIASTANTI \| Yeni Yulianti (Spelling Variation) | 0.783 | Yuliastanti loses the syllable "sta" in Yulianti; three deleted letters cost too much in Jaro-Winkler (0.61). | Syllable-elision rule: the shorter token is a subsequence of the longer, six letters or more, same first and last three letters, one to four letters dropped, score 0.88. | 0.892 |

Trade-offs. The partial-name rule means "John Smith" against "John" now scores 0.92 (a match at the default threshold) where it used to score 0.72. That is what the labelled set expects, but it will flag more mononym screening hits; switch it off in Settings or lower the credit if you want the old behaviour. It only applies when both names are written in Latin script and the single token has four letters or more: with native-script names it raised the false-positive rate on the Wikidata held-out set (for example Hindi from 0.013 to 0.049), so it is off there. The Indonesian fold is restricted to tokens ending in -dro, -tro, -ro, -mo, -no, -wo, -so, -to or -yo against -a, so Pablo, Marco and Mario are unaffected. Unchanged by these rules: tamga-benchmark max-F1 0.9716 and AUC 0.990; the synthetic golden set F1 0.970 → 0.967. Hendro / Hendra is only 0.006 above the threshold, so a different mononym pair may still fall short.

## Review round 5 — transliterated Western names written in Han (乔治·布什 = George Bush)

Reported case: 乔治布什 scored 0.16 against George Bush. The matcher treated every Han string as a Chinese name (surname first, Pinyin: Qiao Zhi Bu Shi), which can only match a Latin spelling of the same Chinese name. Chinese renders foreign names by sound, using a fairly closed set of "transliteration words" (乔治 George, 约翰 John, 布什 Bush), so the fix has to translate back, not romanise.

| Stage | What was added |
|---|---|
| Data | About 36,000 Wikidata person records (CC0) with a Chinese label containing a middle dot and an English label (32,500 aligned word by word), for people from the US, UK, France, Germany, Italy, Spain, Australia, Ireland, Poland and Russia. Words are aligned position by position (particles such as van / de are merged into the next word), traditional characters are folded to simplified. Result: a dictionary of transliteration words with up to four English spellings each (约翰 → john, 布希 and 布什 → bush). |
| Segmentation | With a middle dot each piece is one name word. Without one (乔治布什) a minimum-cost cover picks reliable dictionary words and treats an unseen run as one phonetic word; an unseen run of four or more characters is also tried split into given name plus surname. |
| Unseen words | A learned syllable-to-letters model: expectation-maximisation over the aligned pairs learns how each Pinyin syllable is usually spelled (qiao → jo, geor; zhi → ge; shi → s, sch; luo → ro, lo). A Han word is scored against an English token by the best monotone alignment. This is the fallback channel for words that are not in the dictionary; its likelihood is mapped to a token score between 0.65 and 0.95. Heuristic and flagged as such in the explanation. |
| Scoring | A new extra variant "Han → Western name": given-first, last word is the surname, single Latin initials kept (乔治·W·布什), so it competes with the Chinese-name reading and the better one wins. Chinese names are unaffected: 王伟 \| Wang Wei is still 1.000 and 李伟 \| Li Mei still 0.689. |

Held-out test half (Wikidata IDs hashed to dev / test, the dictionary and the letter model are built from the dev half only, parameters tuned on a further slice of dev):

| Condition | Before (F1) | After: P / R / F1 | AUC |
|---|---|---|---|
| Chinese label with middle dots vs English label (56,331 pairs: positives, random, same-surname and same-given-name negatives) | 0.005 | 0.970 / 0.848 / 0.905 | 0.748 → 0.979 |
| Same labels with the dots removed (乔治布什 style) | 0.052 | 0.967 / 0.745 / 0.841 | 0.710 → 0.938 |

Regression: tamga benchmark max-F1 0.9716 and AUC 0.9903 and synthetic golden F1 0.967 are unchanged; 4,000 random Chinese names against random English names produced no false matches, with or without the feature.

Limits. The shipped dictionary includes every harvested row, so famous names (Bush, Trump, Putin, Merkel) are in it and score 1.00; the held-out numbers above are what to expect for names it has not seen. A name whose surname is unseen typically lands at 0.75 to 0.85, just under the default threshold (the largest miss category). Taiwan, Hong Kong and mainland conventions differ (布什 / 布希) and are covered only where Wikidata has both. Wikidata rate-limited the harvest, so Canada and the Netherlands are thin, and Sweden, Brazil, India, Iran, Egypt, Turkey and Israel are missing; Arabic, Indian and Slavic names written in Han are the least covered. Han names that are genuinely Chinese but sound like a Western name (马克 / Mark) can now match both readings; that is intended, and the Chinese-name reading is still shown in the explanation.

## Review round 6 — false negatives in the independent benchmark and the weak-scripts sample

Both samples had positives scoring below 0.85. Every miss was read individually, then the full 4,404-pair tamga set and the held-out Wikidata test halves were scanned for the same causes. Figures below are on the held-out halves (rules tuned on the dev half only, dictionaries rebuilt from the dev half for the held-out run).

| Cause | Example | Fix |
|---|---|---|
| Katakana and Hangul names of Western people had no route (recall about 40% and 3%) | ジョージ・ブッシュ, 조지 부시 vs George Bush | New loan engine (loan.js): a dictionary of word pairs and a learned unit→letters model (EM over katakana morae and Hangul syllables), as for Han in round 5. Katakana F1 0.555 → 0.953, Hangul 0.053 → 0.909. |
| Japanese given names written with kanji read as nanori | 貴, 子, 代, 恵 in given names | Position-aware nanori reading model learned from JMnedict (first, last or only character), mixed kanji surname with kana given name, and the imperial titles (天皇, Emperor) dropped. |
| Vietnamese in Western order | An Nguyen Van | Rotation fix in the Vietnamese rule. |
| Bengali: ওয় read as oy, so Wadud became oyadud | আল ওয়াদুদ vs Al Wadud 0.62 → 0.98 | ওয় is the glide w. Haque and Hoque fold to hak; f and ph fold to p; ch, sh and s fold to s for Bengali. |
| Bengali: Sheikh stripped as a title when it is the given name | শেখ হাসিনা vs Sheikh Hasina 0.72 → 0.98 | Sheikh is kept when removing it would leave a single token. |
| Muhammad abbreviations | মো. শাহজাহান vs Md. Shahjahan | Mohammad, Muhammad, Md and Mo are one class; a leading Muhammad is optional in names of three or more tokens. |
| Tamil, Malayalam, Telugu, Kannada initials | எ. பொன்னுசாமி vs A. Ponnusamy 0.52 → 0.90 | A single akshara in a multi-word name offers its confusable first letters (p/b, k/g, t/d, e/a). More letter names for Malayalam, Kannada, Telugu, Gujarati and Gurmukhi (ਐੱਨ). Tamil vowel-aware skeleton tier. |
| Uzbek Cyrillic against Uzbek Latin | Мўйдинхўжайев vs Mo'ydinxo'jayev 0.70 → 0.99 | The alternate-reading cap trimmed the correct reading away; ў, ғ, ҳ, қ words now always get one deterministic Uzbek Latin reading. Tajik ҷ also reads dj. |
| One threshold for all scripts | Tamil optimum 0.66, Bengali 0.84 | Per-script calibration: a monotone rescale puts each script's dev-optimal operating point on the global threshold. The raw score is kept, AUC is unchanged. Hangul is calibrated only for Western names. |

| Held-out test, F1 at 0.85 | Before | Now |
|---|---|---|
| Japanese (kanji) | 0.915 | 0.957 |
| Japanese (katakana foreign names) | 0.555 | 0.953 |
| Korean (native) | 0.940 | 0.951 |
| Korean (Hangul foreign names) | 0.053 | 0.909 |
| Vietnamese | 0.927 | 0.933 |
| Hindi / Marathi / Gujarati | 0.946 / 0.933 / 0.944 | 0.952 / 0.940 / 0.952 |
| Punjabi / Bengali | 0.915 / 0.891 | 0.938 / 0.938 |
| Tamil / Telugu / Malayalam / Kannada | 0.866 / 0.922 / 0.894 / 0.916 | 0.908 / 0.938 / 0.918 / 0.933 |
| tamga 4,404 persons, max-F1 / AUC | 0.9716 / 0.9903 | 0.9733 / 0.9909 |
| tamga 600-pair sample, F1 at 0.85 | n/a | 0.979 (5 misses, all label noise) |

What is left is label noise rather than matching error. All five misses in the 600-pair tamga sample pair different people (Ivan Osipov | Ivan Spiridonov, Anna Dudorina | Anna Vladimirovna Kulashova), and the same holds for most of the 62 misses in the full set. In the Wikidata sets, the Bengali and Tamil false positives are mostly different people who share a name (আমিনুল ইসলাম | Aminul Islam Mintu), so no name matcher can separate them.

Trade-offs. Per-script calibration raises Tamil recall from 0.82 to 0.92 and lowers precision from 0.98 to 0.90 (same-surname negatives such as A. Ramasamy vs Erode Venkatappa Ramasamy rise); turn it off in Settings if precision matters more. Extending the mononym-vs-full-name rule across scripts was tried and rejected: it lowered Hindi precision from 0.989 to 0.960. The Hangul threshold was estimated on a dev dictionary that overlaps its own words and then confirmed on the held-out half (held-out optimum 0.68, used 0.69). The Hangul dictionary has about 10k rows against 50k+ for katakana and Han, so unseen Hangul surnames remain the weakest case. As in round 5 the shipped dictionaries include the test words, so the in-app samples for katakana, Hangul and Han are optimistic; the table above is the held-out figure.

Data: Wikidata labels (CC0) for katakana and Hangul pairs, JMnedict (EDRDG, CC BY-SA) for nanori, tamga-benchmark (CC BY 4.0) for the independent set.

## Sources and data provenance

- Nickname links: [carltonnorthern/nicknames](https://github.com/carltonnorthern/nicknames)
- Pinyin table: [pypinyin](https://github.com/mozillazg/python-pinyin); Jyutping table: [ToJyutping](https://github.com/CanCLID/ToJyutping); traditional/simplified folding: [OpenCC](https://github.com/BYVoid/OpenCC)
- Transliteration table: [anyascii](https://github.com/anyascii/anyascii); script handling reference: [rigour](https://github.com/opensanctions/rigour)
- String metric reference implementation used for checking: [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz); phonetics: [double-metaphone](https://github.com/words/double-metaphone) (MIT); not implemented: [Beider-Morse Phonetic Matching](https://stevemorse.org/phonetics/bmpm.htm)
- Name reference pack and legal forms: [rigour](https://github.com/opensanctions/rigour) (MIT, Wikidata-derived); independent benchmark: [tamga-benchmark](https://github.com/alibek-git/tamga-benchmark) (CC BY 4.0); design reference: [OpenSanctions logic-v2](https://www.opensanctions.org/articles/2025-09-11-logic-v2/)
- Round 3 data: [JMnedict](http://ftp.edrdg.org/pub/Nihongo/JMnedict.xml.gz) (EDRDG licence, CC BY-SA 4.0); [Unihan database](https://www.unicode.org/Public/UCD/latest/ucd/Unihan.zip) (Unicode licence); held-out labels from [Wikidata](https://query.wikidata.org/sparql) (CC0)
- Round 5 data: Chinese and English labels of people from [Wikidata](https://query.wikidata.org/sparql) (CC0), used to learn the Han → Western transliteration dictionary and syllable model.
- Improvements after the port: [NETransliteration-COLING2018](https://github.com/steveash/NETransliteration-COLING2018) (Wikidata names, CC0; [Merhav and Ash 2018](https://arxiv.org/abs/1808.02563)), Wikidata snapshot and OFAC extract of [tamga-benchmark](https://github.com/alibek-git/tamga-benchmark); organisation vocabulary of [rigour](https://github.com/opensanctions/rigour) (MIT); evaluation cases of [nomenklatura](https://github.com/opensanctions/nomenklatura) (MIT, not bundled); old and new Japanese character forms from [OpenCC](https://github.com/BYVoid/OpenCC) (Apache 2.0)
- Optional embedding model: [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) via [Ollama](https://ollama.com/library/bge-m3); scaling references: [Splink](https://github.com/moj-analytical-services/splink), [FAISS](https://github.com/facebookresearch/faiss)

## Known limits

- Short Chinese names in dialect or foreign spelling are the weakest case for people (held-out recall 73%): Hong Kong names often pair an English given name with a Chinese one, and rare Hokkien or Teochew spellings (Khaw = 许) are not in the training names.
- Name order is inferred by testing both orders and penalising a swap by 4%. A Western given name that is also a Chinese surname can resolve ambiguously: set the order hint when you know it.
- Latin-to-Latin variants between Slavic romanisations (Topuzidis vs Topuzydys) are only recovered when a Cyrillic original or the name pack provides the link. There is no Beider-Morse implementation.
- Japanese irregular readings, and Tamil and Bengali (where namesakes are common) remain the weakest cases; see rounds 3 and 6 above.
- Heteronyms, regional variants (Hakka, Teochew, Thai romanisation), Sinhala, Thai, Khmer, Burmese and other Southeast Asian scripts are handled by the generic table only and have not been evaluated.
