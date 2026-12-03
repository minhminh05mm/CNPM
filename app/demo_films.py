"""Film references used in the showcase fixture and displayed on movie cards."""

from datetime import date, timedelta, timezone
from typing import NamedTuple


VIETNAM_TIME = timezone(timedelta(hours=7))


class DemoFilm(NamedTuple):
    title: str
    duration_min: int
    premiere: date
    source: str


# Reference dates and runtimes follow the linked film pages. The demo
# cinema's screening dates come separately from its published showtimes.
SHOWCASE_FILMS = (
    DemoFilm("Zootopia 2", 108, date(2025, 11, 26), "https://movies.disney.com/zootopia-2"),
    DemoFilm("Lilo & Stitch", 112, date(2025, 5, 23), "https://movies.disney.com/lilo-and-stitch-2025"),
    DemoFilm("Mẹ Mìn: Giao Kèo Với Quỷ", 113, date(2026, 12, 2),
             "https://www.betacinemas.vn/chi-tiet-phim.htm?gf=93587603-bc41-47f5-bf71-4849af729c05"),
    DemoFilm("Elio", 99, date(2025, 6, 20), "https://movies.disney.com/elio"),
    DemoFilm("Inside Out 2", 96, date(2024, 6, 14), "https://movies.disney.com/inside-out-2"),
    DemoFilm("Toy Story", 85, date(1995, 11, 22), "https://movies.disney.com/toy-story"),
    DemoFilm("Soul", 100, date(2020, 12, 25), "https://movies.disney.com/soul"),
    DemoFilm("Moana 2", 100, date(2024, 11, 27), "https://movies.disney.com/moana-2"),
    DemoFilm("Ratatouille", 111, date(2007, 6, 29), "https://movies.disney.com/ratatouille"),
    DemoFilm("Encanto", 102, date(2021, 11, 24), "https://movies.disney.com/encanto"),
    DemoFilm("Frozen 2", 104, date(2019, 11, 27), "https://movies.disney.com/frozen-2"),
    DemoFilm("Coco", 106, date(2017, 10, 27), "https://movies.disney.com/coco"),
    DemoFilm("Elemental", 103, date(2023, 6, 16), "https://movies.disney.com/elemental"),
    DemoFilm("The Incredibles", 115, date(2004, 11, 5), "https://movies.disney.com/the-incredibles"),
    DemoFilm("Incredibles 2", 118, date(2018, 6, 13), "https://movies.disney.com/incredibles-2"),
    DemoFilm("Monsters, Inc.", 95, date(2001, 11, 2), "https://movies.disney.com/monsters-inc"),
    DemoFilm("Turning Red", 100, date(2022, 3, 11), "https://movies.disney.com/turning-red"),
    DemoFilm("Luca", 95, date(2021, 6, 18), "https://movies.disney.com/luca"),
    DemoFilm("Mufasa: The Lion King", 118, date(2024, 12, 20), "https://movies.disney.com/mufasa-the-lion-king"),
    DemoFilm("Inside Out", 95, date(2015, 6, 19), "https://movies.disney.com/inside-out"),
)
