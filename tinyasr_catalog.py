"""Official TinyASR packs; variants share the same downloaded model file."""
GROUPS = {
'am':'am:Amharic','ar':'ar:Arabic|ar-EG:Arabic (Egypt)|ar-Levantine:Arabic (Levant)|ar-Gulf:Arabic (Gulf)|ar-IQ:Arabic (Iraq)|ar-MA:Arabic (Morocco)|ar-DZ:Arabic (Algeria)|ar-TN:Arabic (Tunisia)|ar-LY:Arabic (Libya)|ar-SD:Arabic (Sudan)|ar-YE:Arabic (Yemen)|ar-MR:Arabic (Mauritania)',
'be':'be:Belarusian','bg-sr-hr-bs-sl-mk':'bg:Bulgarian|sr:Serbian (Cyrillic)|sr_latn:Serbian (Latin)|hr:Croatian|bs:Bosnian|sl:Slovenian|mk:Macedonian',
'bn':'bn:Bengali','el':'el:Greek','en-es-it-pt':'es:Spanish|it:Italian|pt:Portuguese',
'en-km':'km:Khmer','en-ru-uk':'en:English|ru:Russian|uk:Ukrainian','fa':'fa:Persian',
'fr-de':'fr:French|de:German','gu-bn-pa-si-or-as':'gu:Gujarati|pa:Punjabi|si:Sinhala|or:Odia|as:Assamese',
'he':'he:Hebrew','hi-mr-ur':'hi:Hindi|mr:Marathi|ur:Urdu','hu-fi-et':'hu:Hungarian|fi:Finnish|et:Estonian',
'id-ms':'id:Indonesian|ms:Malay','ja':'ja:Japanese|ja-Hira:Japanese (Hiragana)|ja-Kana:Japanese (Katakana)',
'ka-hy':'ka:Georgian|hy:Armenian','kk-ky':'kk:Kazakh|ky:Kyrgyz','ko':'ko:Korean',
'ku':'ku-Kurmanji:Kurdish (Kurmanji)|ku-Sorani:Kurdish (Sorani)','lt-lv':'lt:Lithuanian|lv:Latvian',
'mn':'mn:Mongolian','my':'my:Burmese','nl-sv-no-da-is-af':'nl:Dutch|sv:Swedish|no:Norwegian (Bokmal)|no-Nynorsk:Norwegian (Nynorsk)|da:Danish|is:Icelandic|af:Afrikaans',
'pl-cs-sk':'pl:Polish|cs:Czech|sk:Slovak','ro-sq':'ro:Romanian|sq:Albanian','ta-te-kn-ml':'ta:Tamil|te:Telugu|kn:Kannada|ml:Malayalam',
'tg':'tg:Tajik','th-lo':'th:Thai|lo:Lao','tk':'tk:Turkmen','tr-az':'tr:Turkish|az:Azerbaijani',
'tt-ba':'tt:Tatar|ba:Bashkir','uz':'uz-Latn:Uzbek (Latin)|uz-Cyrl:Uzbek (Cyrillic)|uz-Latin-Russian:Uzbek (Mixed)',
'vi':'vi:Vietnamese','yue':'yue:Cantonese','zh':'zh:Chinese (Simplified)|zh-Hant:Chinese (Traditional)'}
LANGUAGES={}
for pack, group in GROUPS.items():
    for entry in group.split('|'):
        code,name=entry.split(':',1); LANGUAGES[name]=(code,pack+'.tzf')
# Primary language remains Persian; bilingual vocabulary is supplied by the en-fa pack.
LANGUAGES['Persian + English (Mixed)']=('fa','en-fa.tzf')
DEFAULT_LANGUAGES=('Persian','English','Persian + English (Mixed)','Auto')
