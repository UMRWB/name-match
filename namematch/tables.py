"""Linguistic tables (generated from the original NameMatch app; safe to edit by hand)."""
from __future__ import annotations

# Cyrillic letter -> romanisations used by different systems (most common first)
CYRILLIC_READINGS = {
    'а': ['a'], 'б': ['b'], 'в': ['v', 'w'], 'г': ['g', 'h'], 'ґ': ['g'], 'д': ['d'],
    'ё': ['yo', 'e', 'io', 'jo', 'o'], 'є': ['ye', 'ie', 'e', 'je'], 'ж': ['zh', 'j', 'z'], 'з': ['z'],
    'и': ['i', 'y'], 'і': ['i'], 'ї': ['yi', 'i', 'ji', 'ii'], 'й': ['y', 'i', 'j'], 'к': ['k'], 'л': ['l'],
    'м': ['m'], 'н': ['n'], 'о': ['o'], 'п': ['p'], 'р': ['r'], 'с': ['s'], 'т': ['t'], 'у': ['u'],
    'ў': ['u', 'w', 'o'], 'ф': ['f'], 'х': ['kh', 'h', 'x', 'ch'], 'ц': ['ts', 'c', 'tz', 'z'],
    'ч': ['ch', 'c', 'tch'], 'ш': ['sh', 's'], 'щ': ['shch', 'sch', 'shh', 'sh'], 'ъ': [''], 'ы': ['y', 'i'],
    'ь': [''], 'э': ['e'], 'ю': ['yu', 'iu', 'ju', 'u'], 'я': ['ya', 'ia', 'ja', 'a'], 'ә': ['a', 'ae'],
    'ғ': ['gh', 'g'], 'қ': ['q', 'k'], 'ң': ['ng', 'n'], 'ө': ['o', 'oe'], 'ү': ['u', 'ue'], 'ұ': ['u'],
    'һ': ['h'], 'ҳ': ['h'], 'ҷ': ['j', 'dzh', 'dj'], 'ӣ': ['i'], 'ӯ': ['u'], 'ј': ['j'], 'љ': ['lj'], 'њ': ['nj'],
    'ћ': ['c', 'ch'], 'ђ': ['dj', 'd'], 'џ': ['dz', 'dzh'],
}

# Uzbek Cyrillic -> 1995/2021 Uzbek Latin alphabet
UZBEK_LATIN = {
    'ў': 'o', 'ғ': 'g', 'х': 'x', 'ҳ': 'h', 'қ': 'q', 'ж': 'j', 'ш': 'sh', 'ч': 'ch', 'ц': 'ts', 'й': 'y',
    'ю': 'yu', 'я': 'ya', 'ё': 'yo', 'э': 'e', 'ъ': '', 'ь': '', 'щ': 'shch', 'ы': 'i',
}

# East-Slavic given names that are equivalent across Russian / Ukrainian / Belarusian, plus diminutives
SLAVIC_NAMES = [
    'vladimir volodymyr uladzimir wladimir volodimir',
    'aleksandr alexander oleksandr alaksandr aliaksandr alyaksandr alexandr olexander oleksander aleksander alexandre alyaksandar alaksandar',
    'sergey sergei sergej serhii serhiy sergiy siarhei syarhey siarhey serhij sergij',
    'dmitry dmitriy dmitri dmitrij dmytro dzmitry dzmitriy dzmitryi dmitrii',
    'nikolay nikolai nikolaj mykola mikalay mikolay nikalai nikolaj nicolai',
    'mikhail mihail mykhailo mikhailo mikhal mihajl mihaylo mihail',
    'evgeny evgeniy evgenii yevgeny yevgeniy yevhen yevhenii yauhen yauheni jauhen eugene yevheniy evgenij',
    'andrey andrei andrej andriy andrii andrij andre',
    'aleksey alexey aleksei alexei oleksiy oleksii alyaksey aliaksei alexej aleksej oleksij',
    'yuri yury yuriy yurii jurij yuryi iurii juri', 'igor ihor ihar igar', 'viktor victor wiktor',
    'oleg aleh oleh', 'pavel pavlo paval pavlo', 'petr pyotr petro piotr pyatro pjotr pyotre pyatr',
    'grigory grigoriy grigorii hryhorii hryhoriy ryhor hrihory grigori grigorij gregory',
    'vasily vasiliy vasyl vasil vasili vasilii vasilij', 'fyodor fedor fedir fiodar fiodor',
    'anatoly anatoliy anatolii anatol anatolij', 'vyacheslav viacheslav vyacheslaw viachaslau',
    'yaroslav iaroslav yaroslaw jaroslav', 'konstantin kostiantyn kanstantsin kostyantyn konstantyn',
    'leonid leanid', 'maxim maksim maksym maxime', 'stepan stsiapan', 'timofey tymofiy tsimafei timofei tymofii',
    'anastasia anastasiya nastassia nastasiya anastasiia',
    'ekaterina yekaterina kateryna katsyaryna katerina yekaterina ekaterine', 'elena yelena olena alena helena',
    'olga olha volha olha', 'tatyana tatiana tetiana tatsiana tatyana',
    'natalya natalia nataliia natallia nataliya', 'svetlana svitlana sviatlana', 'irina iryna iryna',
    'galina halyna halina', 'lyudmila liudmyla lyudmyla ludmila ludmyla', 'maria mariya mariia maryia',
    'yulia yuliya yuliia julia iuliia', 'viktoria viktoriya viktoriia', 'nikita mykyta mikita', 'bogdan bohdan',
    'denis denys dzianis', 'artem artyom artiom', 'ruslan ruslan', 'boris borys barys',
    'alexandra oleksandra aleksandra', 'valery valeriy valerii valeri valerij', 'valentin valentyn valyantsin',
    'vitaly vitaliy vitalii vitali vitalij', 'vladislav vladyslav uladzislau wladyslaw', 'ivan iwan',
    'yan jan ian', 'semyon semen symon siamion', 'zakhar zakhary zakhariy',
    'gennady gennadiy hennadiy hennadii henadz', 'nadezhda nadiya nadzeya', 'vera viera',
    'lyubov liubov liubou lubov', 'inna', 'larisa larysa', 'oksana aksana',
    'dmitry dima dimka mitya mitia dimitri dimitry', 'aleksandr alexander sasha sanya shura sashka',
    'sergey seryozha serezha seryoga serge', 'mikhail misha mishka mikhalych', 'ivan vanya vanka vania',
    'nikolay kolya kolia kolyan', 'pavel pasha pavlik', 'petr petya petia pyotr',
    'vladimir volodya vova vovka vlad', 'aleksey alyosha lyosha alesha alyoshka alex',
    'evgeny zhenya zhenia evgen', 'andrey andryusha andryukha', 'yuri yura yurik', 'oleg olezhka',
    'viktor vitya vitia vic', 'vasily vasya vasia', 'konstantin kostya kostia kost', 'maksim maks max',
    'anatoly tolya tolia', 'vitaly vitalik vitalya', 'ekaterina katya katia kate katherine',
    'elena lena lenka helen', 'maria masha mariya mary marie', 'anna anya anka annie',
    'tatyana tanya tania tatiana', 'natalya natasha natalia nata', 'olga olya olia olenka',
    'svetlana sveta svetka', 'irina ira irisha', 'anastasia nastya nastia stasya', 'darya dasha daria dariya',
    'ludmila lyuda luda mila lyudmila', 'galina galya galia', 'yulia yula yulya', 'viktoria vika vikka',
]

# Look-alike letters (homoglyphs)
LATIN_TO_CYRILLIC = {
    'A': 'А', 'a': 'а', 'B': 'В', 'C': 'С', 'c': 'с', 'E': 'Е', 'e': 'е', 'H': 'Н', 'I': 'І', 'i': 'і', 'K': 'К',
    'k': 'к', 'M': 'М', 'O': 'О', 'o': 'о', 'P': 'Р', 'p': 'р', 'T': 'Т', 'X': 'Х', 'x': 'х', 'Y': 'У', 'y': 'у',
}

GREEK_TO_LATIN = {
    'Α': 'A', 'Β': 'B', 'Ε': 'E', 'Η': 'H', 'Ι': 'I', 'Κ': 'K', 'Μ': 'M', 'Ν': 'N', 'Ο': 'O', 'Ρ': 'P', 'Τ': 'T',
    'Υ': 'Y', 'Χ': 'X', 'Ζ': 'Z', 'ο': 'o', 'ι': 'i',
}

# Revised Romanization of Hangul jamo
HANGUL_INITIALS = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]

HANGUL_VOWELS = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi", "yu", "eu", "ui", "i"]

HANGUL_FINALS = ["", "k", "k", "k", "n", "n", "n", "t", "l", "k", "m", "l", "l", "l", "p", "l", "m", "p", "p", "t", "t", "ng", "t", "t", "k", "t", "p", "t"]

TURKIC_PATRONYMIC_WORDS = frozenset("""
ugli uglu ogli oglu ogly uly ulu kyzy kizi qizi gyzy qyzy uulu kyzi uli
""".split())

# Patronymic particles dropped after transliteration
PARTICLES = frozenset("""
bin binti bte bt binte ibn bn bint abn bnt
""".split())

# Surname prefixes merged with the following token
PREFIXES = frozenset("""
al el ul van von der den ter ten del della degli dos
""".split())

# ISCII-ordered Brahmic blocks, keyed by offset inside the 128-code-point block
INDIC_VOWELS = {
    5: 'a', 6: 'a', 7: 'i', 8: 'i', 9: 'u', 10: 'u', 11: 'ri', 12: 'li', 13: 'e', 14: 'e', 15: 'e', 16: 'ai',
    17: 'o', 18: 'o', 19: 'o', 20: 'au',
}

INDIC_CONSONANTS = {
    21: 'k', 22: 'kh', 23: 'g', 24: 'gh', 25: 'ng', 26: 'ch', 27: 'chh', 28: 'j', 29: 'jh', 30: 'n', 31: 't',
    32: 'th', 33: 'd', 34: 'dh', 35: 'n', 36: 't', 37: 'th', 38: 'd', 39: 'dh', 40: 'n', 41: 'n', 42: 'p',
    43: 'ph', 44: 'b', 45: 'bh', 46: 'm', 47: 'y', 48: 'r', 49: 'r', 50: 'l', 51: 'l', 52: 'zh', 53: 'v', 54: 'sh',
    55: 'sh', 56: 's', 57: 'h',
}

INDIC_VOWEL_SIGNS = {
    62: 'a', 63: 'i', 64: 'i', 65: 'u', 66: 'u', 67: 'ri', 68: 'ri', 69: 'e', 70: 'e', 71: 'e', 72: 'ai', 73: 'o',
    74: 'o', 75: 'o', 76: 'au',
}

NUKTA = {
    'k': 'q', 'kh': 'kh', 'g': 'gh', 'j': 'z', 'd': '§', 'dh': '¶', 'ph': 'f', 'y': 'y',
}

# Tamil is not ISCII-ordered: keyed by offset from U+0B00
TAMIL_VOWELS = {
    133: 'a', 134: 'a', 135: 'i', 136: 'i', 137: 'u', 138: 'u', 142: 'e', 143: 'e', 144: 'ai', 146: 'o', 147: 'o',
    148: 'au',
}

TAMIL_CONSONANTS = {
    149: 'k', 153: 'ng', 154: 'ch', 156: 'j', 158: 'nj', 159: 't', 163: 'n', 164: 'th', 168: 'n', 169: 'n',
    170: 'p', 174: 'm', 175: 'y', 176: 'r', 177: 'r', 178: 'l', 179: 'l', 180: 'zh', 181: 'v', 182: 'sh',
    183: 'sh', 184: 's', 185: 'h',
}

TAMIL_VOWEL_SIGNS = {
    190: 'a', 191: 'i', 192: 'i', 193: 'u', 194: 'u', 198: 'e', 199: 'e', 200: 'ai', 202: 'o', 203: 'o', 204: 'au',
}

MALAYALAM_CHILLU = {
    3450: 'n', 3451: 'n', 3452: 'r', 3453: 'l', 3454: 'l', 3455: 'k',
}

# Spelled-out Latin letters used as initials (ए. के. एंटोनी = A. K. Antony)
INDIC_LETTER_NAMES = {
    'ए': 'a', 'बी': 'b', 'सी': 'c', 'डी': 'd', 'ई': 'e', 'एफ': 'f', 'जी': 'g', 'एच': 'h', 'आई': 'i', 'जे': 'j',
    'के': 'k', 'एल': 'l', 'एम': 'm', 'एन': 'n', 'ओ': 'o', 'पी': 'p', 'क्यू': 'q', 'आर': 'r', 'एस': 's', 'टी': 't',
    'यू': 'u', 'वी': 'v', 'डब्ल्यू': 'w', 'एक्स': 'x', 'वाई': 'y', 'जेड': 'z', 'ज़ेड': 'z', 'எச்': 'h', 'ஐ': 'i',
    'ஓ': 'o', 'யூ': 'u', 'கியூ': 'q', 'டபிள்யூ': 'w', 'எக்ஸ்': 'x', 'வை': 'y', 'இசட்': 'z', 'எஃப்': 'f', 'ஜெ': 'j',
    'டி.': 'd', 'எம.': 'm', 'എച്ച്': 'h', 'എൽ': 'l', 'ഇ': 'e', 'ഐ': 'i', 'ജെ': 'j', 'ഒ': 'o', 'യു': 'u',
    'ഡബ്ല്യു': 'w', 'ഇസഡ്': 'z', 'ക്യു': 'q', 'എഫ്': 'f', 'വൈ': 'y', 'എക്സ്': 'x', 'എം.': 'm', 'ಎಚ್': 'h',
    'ಎಲ್': 'l', 'ಇ': 'e', 'ಐ': 'i', 'ಜೆ': 'j', 'ಒ': 'o', 'ಯು': 'u', 'ಎಫ್': 'f', 'ವೈ': 'y', 'ಕ್ಯೂ': 'q',
    'ಡಬ್ಲ್ಯೂ': 'w', 'ಎಕ್ಸ್': 'x', 'ಝಡ್': 'z', 'ಎಮ್': 'm', 'ಜೆಡ್': 'z', 'ఎచ్': 'h', 'ఐ': 'i', 'జె': 'j', 'ఓ': 'o',
    'యు': 'u', 'వై': 'y', 'ఎఫ్': 'f', 'క్యూ': 'q', 'డబ్ల్యూ': 'w', 'ఎక్స్': 'x', 'జెడ్': 'z', 'એચ': 'h', 'એલ': 'l',
    'એફ': 'f', 'એન': 'n', 'આઈ': 'i', 'જે': 'j', 'ઓ': 'o', 'યુ': 'u', 'વાય': 'y', 'ઈ': 'e', 'ડબલ્યુ': 'w',
    'એક્સ': 'x', 'ઝેડ': 'z', 'ਐੱਨ': 'n', 'ਐੱਚ': 'h', 'ਐੱਲ': 'l', 'ਐੱਫ': 'f', 'ਆਈ': 'i', 'ਜੇ': 'j', 'ਓ': 'o',
    'ਯੂ': 'u', 'ਵਾਈ': 'y', 'ਈ': 'e', 'ਐੱਕਸ': 'x', 'ਜ਼ੈੱਡ': 'z', 'এফ': 'f', 'ডব্লিউ': 'w', 'জেড': 'z', 'এক্স': 'x',
    'কিউ': 'q', 'এইচ': 'h', 'এ': 'a', 'বি': 'b', 'সি': 'c', 'ডি': 'd', 'ই': 'e', 'জি': 'g', 'আই': 'i', 'জে': 'j',
    'কে': 'k', 'এল': 'l', 'এম': 'm', 'এন': 'n', 'ও': 'o', 'পি': 'p', 'আর': 'r', 'এস': 's', 'টি': 't', 'ইউ': 'u',
    'ভি': 'v', 'ওয়াই': 'y', 'எ': 'e', 'ஏ': 'a', 'பி': 'p', 'சி': 'c', 'டி': 'd', 'ஈ': 'e', 'ஜி': 'g', 'ஜே': 'j',
    'கே': 'k', 'எல்': 'l', 'எம்': 'm', 'என்': 'n', 'ஆர்': 'r', 'எஸ்': 's', 'டீ': 't', 'வி': 'v', 'ఏ': 'a',
    'బి': 'b', 'సి': 'c', 'డి': 'd', 'ఈ': 'e', 'జి': 'g', 'కె': 'k', 'ఎల్': 'l', 'ఎన్': 'n', 'ఎం': 'm', 'పి': 'p',
    'ఆర్': 'r', 'ఎస్': 's', 'టి': 't', 'వి': 'v', 'ಎ': 'a', 'ಬಿ': 'b', 'ಸಿ': 'c', 'ಡಿ': 'd', 'ಜಿ': 'g', 'ಕೆ': 'k',
    'ಎಂ': 'm', 'ಎನ್': 'n', 'ಪಿ': 'p', 'ಆರ್': 'r', 'ಎಸ್': 's', 'ಟಿ': 't', 'ವಿ': 'v', 'എ': 'a', 'ബി': 'b', 'സി': 'c',
    'ഡി': 'd', 'ജി': 'g', 'കെ': 'k', 'എം': 'm', 'എൻ': 'n', 'പി': 'p', 'ആർ': 'r', 'എസ്': 's', 'ടി': 't', 'വി': 'v',
    'ਏ': 'a', 'ਬੀ': 'b', 'ਸੀ': 'c', 'ਡੀ': 'd', 'ਜੀ': 'g', 'ਕੇ': 'k', 'ਐੱਮ': 'm', 'ਪੀ': 'p', 'ਆਰ': 'r', 'ਐੱਸ': 's',
    'ਟੀ': 't', 'ਵੀ': 'v', 'એ': 'a', 'બી': 'b', 'સી': 'c', 'ડી': 'd', 'જી': 'g', 'કે': 'k', 'એમ': 'm', 'પી': 'p',
    'આર': 'r', 'એસ': 's', 'ટી': 't', 'વી': 'v',
}

INDIC_HONORIFICS = frozenset("""
श्री श्रीमती श्रीमान डॉ डा पंडित पं स्वामी कुमारी सुश्री শ্রী শ্রীমতী শ্রীযুক্ত ஸ்ரீ திரு திருமதி
శ్రీ ಶ್ರೀ ശ്രീ ശ്രീമതി શ્રી ਸ੍ਰੀ ਸ਼੍ਰੀ ਸ੍ਰੀਮਤੀ ଶ୍ରୀ
""".split())

# Hiragana -> Hepburn
KANA = {
    'あ': 'a', 'い': 'i', 'う': 'u', 'え': 'e', 'お': 'o', 'か': 'ka', 'き': 'ki', 'く': 'ku', 'け': 'ke', 'こ': 'ko',
    'が': 'ga', 'ぎ': 'gi', 'ぐ': 'gu', 'げ': 'ge', 'ご': 'go', 'さ': 'sa', 'し': 'shi', 'す': 'su', 'せ': 'se', 'そ': 'so',
    'ざ': 'za', 'じ': 'ji', 'ず': 'zu', 'ぜ': 'ze', 'ぞ': 'zo', 'た': 'ta', 'ち': 'chi', 'つ': 'tsu', 'て': 'te', 'と': 'to',
    'だ': 'da', 'ぢ': 'ji', 'づ': 'zu', 'で': 'de', 'ど': 'do', 'な': 'na', 'に': 'ni', 'ぬ': 'nu', 'ね': 'ne', 'の': 'no',
    'は': 'ha', 'ひ': 'hi', 'ふ': 'fu', 'へ': 'he', 'ほ': 'ho', 'ば': 'ba', 'び': 'bi', 'ぶ': 'bu', 'べ': 'be', 'ぼ': 'bo',
    'ぱ': 'pa', 'ぴ': 'pi', 'ぷ': 'pu', 'ぺ': 'pe', 'ぽ': 'po', 'ま': 'ma', 'み': 'mi', 'む': 'mu', 'め': 'me', 'も': 'mo',
    'や': 'ya', 'ゆ': 'yu', 'よ': 'yo', 'ら': 'ra', 'り': 'ri', 'る': 'ru', 'れ': 're', 'ろ': 'ro', 'わ': 'wa', 'ゐ': 'i',
    'ゑ': 'e', 'を': 'o', 'ん': 'n', 'ゔ': 'vu', 'ぁ': 'a', 'ぃ': 'i', 'ぅ': 'u', 'ぇ': 'e', 'ぉ': 'o', 'ゎ': 'wa',
}

KANA_YOON = {
    'ゃ': 'ya', 'ゅ': 'yu', 'ょ': 'yo',
}

KANA_FOREIGN = {
    'ふぁ': 'fa', 'ふぃ': 'fi', 'ふぇ': 'fe', 'ふぉ': 'fo', 'てぃ': 'ti', 'でぃ': 'di', 'うぃ': 'wi', 'うぇ': 'we', 'うぉ': 'wo',
    'しぇ': 'she', 'じぇ': 'je', 'ちぇ': 'che', 'ゔぁ': 'va', 'ゔぃ': 'vi', 'ゔぇ': 've', 'ゔぉ': 'vo', 'とぅ': 'tu', 'どぅ': 'du',
    'つぁ': 'tsa', 'つぃ': 'tsi', 'つぇ': 'tse', 'つぉ': 'tso', 'いぇ': 'ye', 'くぁ': 'kwa', 'ぐぁ': 'gwa', 'てゅ': 'tyu',
    'でゅ': 'dyu', 'ふゅ': 'fyu',
}

VIETNAMESE_COMMON_SURNAMES = frozenset("""
nguyen tran le pham hoang huynh phan vu vo dang bui do ngo
""".split())

VIETNAMESE_STRICT_SURNAMES = frozenset("""
nguyen tran le pham hoang huynh phan vu vo dang bui ngo
""".split())

VIETNAMESE_SURNAMES = frozenset("""
ton that nguyen tran le pham hoang huynh phan vu vo dang bui do ngo duong ly truong dinh trinh luong
lam mai ha cao ta doan to tong ung kieu thai quach luu han lac chau
""".split())

VIETNAMESE_MIDDLE_NAMES = frozenset("""
van thi huu duc ngoc minh quang xuan thanh hong kim bao gia phuc thu hai manh tuan trung viet cong
dinh anh tien hoai nhat the quoc dang khanh duy nam my bich phuong thuy hoang dai thien tri
""".split())

#: Organisation words of scripts without spaces, on top of the rigour vocabulary.
ORGANISATION_WORDS = {
    "ocean": "远洋 遠洋 海洋", "shipping": "航运 航運 海运 海運 船舶 汽船 해운 船務 船务", "logistics": "物流 물류 運輸 运输 운송",
    "precision": "精密 정밀", "machine": "机械 機械 기계", "trade": "贸易 貿易 商事 商貿 商贸 무역 商会", "electronic": "电子 電子 전자",
    "electric": "电气 電気 電氣 전기", "tech": "科技 技术 技術 기술", "industry": "工业 工業 産業 产业 산업 実業 实业 實業",
    "construction": "建设 建設 建筑 건설 工務店", "energy": "能源 에너지", "oil": "石油 석유", "chemical": "化工 化学 化學 화학",
    "steel": "钢铁 鋼鐵 製鉄 製鋼 제철 철강", "auto": "汽车 汽車 自動車 자동차", "aviation": "航空 항공", "bank": "银行 銀行 은행",
    "insurance": "保险 保險 保険 보험", "investment": "投资 投資 투자", "food": "食品 식품", "medical": "医疗 醫療 医療 의료",
    "pharma": "医药 醫藥 製薬 제약", "agriculture": "农业 農業 농업", "fish": "水産 水产 수산", "realty": "地产 不動産 부동산",
    "printing": "印刷 인쇄", "textile": "纺织 紡織 섬유", "university": "大学 大學 대학교", "institute": "研究所 研究院 연구소",
    "factory": "工厂 工場 製作所 공장", "service": "服务 服務 서비스", "international": "国际 國際 国際 국제",
    "development": "开发 開發 開発 개발 发展 發展", "communication": "通信 通讯 통신", "information": "信息 情報 정보",
}

#: Beginnings of Slavic (mostly Russian, Ukrainian, Belarusian) and English words with one meaning in organisation names.
ORGANISATION_STEMS = {
    "north": "север північн паўночн northern north", "south": "южн південн паўднёв southern south",
    "east": "восточн східн усходн eastern east", "west": "западн західн заходн western west",
    "fareast": "дальневосточн", "central": "централь central", "russia": "росси российск russia",
    "belarus": "белорус беларус білорус belarus", "ukraine": "украин україн ukrain", "moscow": "московск moscow",
    "eurasia": "евразийск eurasia", "siberia": "сибирск siberian", "ural": "уральск urals ural", "arctic": "арктич arctic",
    "baltic": "балтийск baltic", "crimea": "крымск crimea", "caspian": "каспийск caspian", "volga": "волжск поволжск volga",
    "factory": "завод фабрик factor plant works mill", "institute": "институт інститут інстытут institut",
    "production": "производств виробнич вытворч production manufactur", "industry": "промышлен промислов прамыслов industr",
    "enterprise": "предприят підприєм прадпрыем enterpris", "assoc": "объединен об'єднан аб'яднан associat ассоциац",
    "scientific": "научн науков навукова scientific science", "research": "исследоват дослідн даследч research",
    "tech": "технолог technolog", "technical": "техническ технічн technical", "design": "конструкторск проектн design",
    "construction": "строитель будівельн будаўніч construct building", "machine": "машиностро машинобуд machine",
    "ship": "судостро судоремонт кораблестро shipbuild", "shipping": "пароходств судоходн shipping",
    "maritime": "морск мореплав marine maritime sea", "river": "речн річков river", "port": "порт port",
    "transport": "транспорт transport", "railway": "железнодорож залізнич чыгуначн railway railroad",
    "aviation": "авиацион авіацій авиа aviation aircraft", "airline": "авиакомпан авиалин airline", "space": "космич space",
    "airport": "аэропорт airport", "electronic": "электронн електронн electronic", "electric": "электрич electric",
    "instrument": "приборостро instrument", "optical": "оптич optic", "mechanical": "механич mechanic",
    "radio": "радио radio", "communication": "связ сувяз зв'язк communicat", "information": "информацион інформацій information",
    "system": "систем system", "security": "безопасност безпек бяспек охран security", "defence": "оборон defence defense",
    "military": "военн військов ваенн military", "weapon": "оруж арсенал weapon arms", "special": "специальн special",
    "oil": "нефт нафт oil petrol", "gas": "газов газ gas", "coal": "угольн вугільн coal", "mining": "горн добыч mining",
    "metal": "металлург металург metallurg", "chemical": "химич хімічн chemical", "energy": "энерг енерг energ power",
    "nuclear": "атомн ядерн nuclear atomic", "steel": "сталь steel", "forest": "лесн лесопром forest timber",
    "agriculture": "сельскохоз аграрн agrar agricult", "food": "продовольств пищев food", "medical": "медицин medic",
    "pharma": "фармацевт pharma", "insurance": "страхов insurance", "bank": "банк bank", "credit": "кредит credit",
    "finance": "финанс фінанс financ", "investment": "инвестиц інвестиц invest", "fund": "фонд fund foundation",
    "trade": "торгов гандлёв trad", "foreign": "внешне зарубеж foreign", "international": "международн міжнародн міжнародн international",
    "state": "государствен державн дзяржаўн state", "federal": "федеральн federal", "national": "национальн національн нацыянальн national",
    "republic": "республик республік рэспублік republic", "ministry": "министерств міністерств ministr", "agency": "агентств agenc",
    "service": "сервисн служб обслужив service", "management": "управляющ управлен керуюч management managing",
    "center": "центр center centre", "university": "университет універсітэт університет universit", "academy": "академи academ",
    "laboratory": "лаборатор laborator", "museum": "музе museum", "education": "образовател образован освіт educat",
    "training": "учебн навчальн training", "sport": "спорт sport", "culture": "культур cultur", "union": "союз спілк union",
    "party": "партия партн партія party", "movement": "движение рух movement", "battalion": "батальон battalion",
    "new": "новое новая новый new", "first": "первый первая первое first", "one": "один", "channel": "канал channel",
    "united": "объединенн об'єднан united", "general": "генеральн general", "private": "частн приватн private",
    "precision": "высокоточн точн precision", "complex": "комплекс complex", "repair": "ремонтн ремонт repair",
    "commercial": "коммерч комерц commercial", "development": "развити развит розвитк development", "social": "социальн social",
    "strategic": "стратегич strategic", "laser": "лазерн laser", "component": "компонент component", "key": "ключев key",
    "digital": "цифров digital", "cyber": "кибер cyber", "unmanned": "беспилотн unmanned", "rocket": "ракет rocket missile",
    "tank": "танк tank", "engine": "двигател моторостро engine motor", "wheel": "колесн wheel", "tractor": "тягач трактор tractor",
    "clearing": "клиринг clearing", "exchange": "бирж exchange", "leasing": "лизинг leasing", "holding": "холдинг holding",
    "group": "групп група group", "company": "компани компан compan", "organisation": "организац організац organi",
    "society": "общество", "logistics": "логист logist", "house": "дом house", "newspaper": "газета newspaper",
    "publish": "издательств видавництв publish", "television": "телевид телерадио televis broadcast", "news": "новост новин news",
    "publicbody": "бюджетн автономн казенн казён учрежден высшего установа budget autonomous institution",
    "solution": "решени рішенн solution decision", "protection": "охран protection", "named": "имени імені named",
    "aid": "помощ допомог aid", "help": "содейств promotion", "polar": "полярн polar",
    "tower": "башн веж tower", "tube": "трубн труба pipe tube", "cement": "цемент cement", "volunteer": "доброволь добраахв volunteer",
    "gold": "золот gold", "mine": "рудник шахт mine", "powder": "порохов powder gunpowder", "brokerage": "брокер broker",
    "business": "бизнес бізнес biznes business", "quantum": "квант quantum", "engineering": "инжинир інжинір inzhinir engineer",
    "automotive": "автомоб auto", "helicopter": "вертолет вертоліт helicopter", "aircraftmaking": "авиастро самолет aircraft",
    "bearing": "подшипник bearing", "glass": "стекл glass", "paper": "бумаж целлюлоз paper pulp", "wood": "древес деревообраб wood",
    "ammunition": "боеприпас патрон ammunition cartridge", "carbon": "углерод carbon", "nitrogen": "азот nitrogen",
    "fertilizer": "удобрен добрив fertili", "grain": "зернов зерно grain", "sugar": "сахар цукр sugar", "fish": "рыбн рибн fish",
    "meat": "мясн meat", "milk": "молоч milk dairy", "tobacco": "табач tobacco", "beer": "пивовар пиво brew beer",
    "water": "водн water", "fire": "пожарн fire", "road": "дорожн автодорож road highway", "bridge": "мост bridge",
    "warehouse": "складск warehouse", "terminal": "терминал terminal", "container": "контейнер container", "customs": "таможен customs",
    "expert": "эксперт expert", "legal": "юридич правов legal law", "consult": "консалт консульт consult", "audit": "аудит audit",
    "certification": "сертификац certificat", "test": "испытательн тестиров testing test", 
    "aerospace": "аэрокосм aerospace", "satellite": "спутник satellite", "navigation": "навигац navigat", "robot": "робот robot",
    "software": "программн software", "computer": "компьютер вычислит comput", "network": "сетев сети network",
    "internet": "интернет internet", "mobile": "мобильн mobile", "telephone": "телефон telephone", "cable": "кабел cable",
    "semiconductor": "полупровод semiconduct", "microelectronic": "микроэлектрон microelectron", "crystal": "кристалл crystal",
    "plasma": "плазм plasma", "physics": "физич физик physic", "chemistry": "химия chemistry", "biology": "биолог biolog",
    "geology": "геолог геофиз geolog geophys", "mathematics": "математич mathemat", "applied": "прикладн applied",
    "experimental": "эксперимент опытн experimental", "innovation": "инновац інновац innovat", "modern": "современн сучасн modern",
    "youth": "молодеж молодіж youth", "children": "детск дитяч child", "women": "женск жіноч women", "veteran": "ветеран veteran",
    "patriotic": "патриот патріот patriot", "orthodox": "православн orthodox", "people": "народн people", "freedom": "свобод freedom",
    "peace": "мира миру peace", "victory": "победа перемог victory", "strength": "сила strength power", "guard": "гвард guard",
    "directorate": "управлени directorate", "department": "департамент отдел department",
    "committee": "комитет комітет камітэт committee", "council": "совет рада council", "chamber": "палата chamber",
    "region": "региональн областн краев region oblast", "city": "городск муницип міськ city municipal", "district": "районн district",
    "interregional": "межрегион interregion", "allrussian": "всероссийск", "public": "общественн громадськ public social",
    "president": "президент прэзідэнц president", "club": "клуб club", "studio": "студия studio", "theatre": "театр theat",
    "library": "библиотек librar", "hospital": "больниц лікарн hospital", "clinic": "клиник clinic", "hotel": "гостиниц готел hotel",
    "restaurant": "ресторан restaurant", "shop": "магазин shop store", "market": "рынок ринок market", 
    "crypto": "крипто crypto", "payment": "платеж payment", "settlement": "расчетн settlement", "depository": "депозитар deposit",
    "capital": "капитал капітал capital", "asset": "актив asset", "partner": "партнер partner", "alliance": "альянс alliance",
    "infrastructure": "инфраструктур infrastruct", "resource": "ресурс resource", "project": "проект project", "program": "програм program",
    "amur": "амурск amur", "ocean": "океан ocean", "arsenal": "арсенал arsenal",
    "lithium": "литий літій lithium",
    "property": "имуществ недвижим майн property estate", "material": "материал material", "equipment": "оборудован обладн equipment",
}
