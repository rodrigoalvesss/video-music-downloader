"""Glossário da revisão de transcrições."""

import unittest

from app import review

GLOSSARY = {
    "Kagle": "Kaggle",
    "Rotan Tomatoes": "Rotten Tomatoes",
    "Júpiter notebook": "Jupyter notebook",
    "Park": "Spark",
    "Júpiter": {"certo": "Jupyter", "exato": True},
}


def fix(text):
    return review.apply_glossary(text, GLOSSARY)[0]


class Glossary(unittest.TestCase):
    def test_corrige_termos(self):
        self.assertEqual(fix("Usei o Kagle e o Rotan Tomatoes."),
                         "Usei o Kaggle e o Rotten Tomatoes.")

    def test_termo_curto_so_igual(self):
        self.assertEqual(fix("Kagles"), "Kagles")          # palavra diferente: não mexe
        self.assertEqual(fix("o park da cidade"), "o park da cidade")
        self.assertEqual(fix("usar o Park"), "usar o Spark")

    def test_contexto_e_modo_exato(self):
        self.assertEqual(fix("abri o Júpiter notebook"), "abri o Jupyter notebook")
        self.assertEqual(fix("o planeta júpiter"), "o planeta júpiter")   # [exato]: minúscula fica
        self.assertEqual(fix("o Júpiter"), "o Jupyter")

    def test_texto_ida_e_volta(self):
        text = review.glossary_to_text(GLOSSARY)
        self.assertEqual(review.glossary_from_text(text), GLOSSARY)


if __name__ == "__main__":
    unittest.main()
