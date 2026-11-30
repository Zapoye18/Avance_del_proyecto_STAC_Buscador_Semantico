"""
Análisis de texto para el buscador: tokenización, stopwords y stemming.

El analizador reproduce el comportamiento por defecto de TfidfVectorizer
(minúsculas, sin acentos, tokens de 2+ caracteres, n-gramas) y permite
activar de forma independiente la eliminación de stopwords y el stemming
en español.
"""

import re
import unicodedata
from functools import lru_cache

# Mismo patrón de tokens que scikit-learn por defecto.
TOKEN_PATTERN = re.compile(r"(?u)\b\w\w+\b")

# Lista en minúsculas y sin acentos (el texto se normaliza antes de filtrar).
# Se dejan fuera a propósito palabras con significado en este dominio:
# negaciones y cuantificadores ("no", "sin", "solo"), numerales ("dos") y
# conectores temporales o de oposición ("antes", "contra").
SPANISH_STOPWORDS = frozenset("""
a al algo algunas algunos ante aquel aquella aquellas aquello aquellos aqui
asi aun aunque cada como con cual cuales cuando cuanta cuantas cuanto cuantos
de del desde donde e el ella ellas ello ellos en entre era eran es esa esas
ese eso esos esta estaba estan estar estas este esto estos fue fueron ha
habia han hasta hay la las le les lo los mas me mi mis mucho muy ni nos
nosotros o os otra otras otro otros para pero poco por porque que quien
quienes se sea sean ser si sido sobre son su sus tambien tan tanto te tiene
tienen todo todos tu tus un una unas uno unos y ya yo
""".split())


def strip_accents(text):
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


@lru_cache(maxsize=1)
def _spanish_stemmer():
    try:
        import snowballstemmer
    except ImportError as error:
        raise ImportError(
            "El stemming requiere el paquete 'snowballstemmer'."
        ) from error

    return snowballstemmer.stemmer("spanish")


@lru_cache(maxsize=50_000)
def stem_word(word):
    return _spanish_stemmer().stemWord(word)


class SpanishAnalyzer:
    """Convierte un texto en la lista de términos que se indexan."""

    def __init__(
        self,
        ngram_range=(1, 2),
        remove_stopwords=False,
        stemming=False,
    ):
        low, high = ngram_range

        if not 1 <= low <= high:
            raise ValueError("ngram_range inválido.")

        self.ngram_range = (low, high)
        self.remove_stopwords = remove_stopwords
        self.stemming = stemming

        if stemming:
            _spanish_stemmer()  # falla temprano si falta el paquete

    def tokens(self, text):
        words = TOKEN_PATTERN.findall(strip_accents(text.lower()))

        if self.remove_stopwords:
            words = [w for w in words if w not in SPANISH_STOPWORDS]

        if self.stemming:
            words = [stem_word(w) for w in words]

        return words

    def __call__(self, text):
        words = self.tokens(text)
        low, high = self.ngram_range
        terms = []

        for n in range(low, high + 1):
            terms.extend(
                " ".join(words[i:i + n])
                for i in range(len(words) - n + 1)
            )

        return terms
