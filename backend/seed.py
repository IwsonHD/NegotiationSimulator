from .domain import Profile, Scenario


DEMO_ID = "reklamacja-pasazera"
DEMO = Scenario(
    name="Reklamacja pasażera",
    description=(
        "Lot pasażera był opóźniony. Pasażer złożył reklamację, a przedstawiciel linii lotniczej "
        "odpowiada w imieniu przewoźnika. Strony mogą negocjować formę i wartość rekompensaty."
    ),
    conditions=(
        "Reklamacja dotyczy jednego fikcyjnego lotu. Rozmowa zaczyna się bez aktywnej oferty. "
        "Strony mogą uzgodnić m.in. przelew lub voucher. Kwoty w scenariuszu są danymi demonstracyjnymi."
    ),
    a=Profile(
        name="Pasażer",
        role="Osoba składająca reklamację",
        private_goals="Preferujesz rekompensatę w formie przelewu i chcesz wynegocjować jak najwyższą kwotę.",
        private_information="Możesz zaakceptować przelew w wysokości 300 zł.",
    ),
    b=Profile(
        name="Linia lotnicza",
        role="Przedstawiciel przewoźnika",
        private_goals="Preferujesz voucher i chcesz zamknąć reklamację przy możliwie niskim koszcie.",
        private_information="Masz upoważnienie do zaoferowania przelewu do 350 zł.",
    ),
    starting_side="a",
    turn_limit=8,
)
