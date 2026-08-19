# Szponciciel — dokument uzupełniający: metryki, eksploracja, parametry i konfigurowalna „prawda"

Ten dokument uzupełnia raport `szponciciel-raport.odt` o rzeczywiste, **wyliczone** przykłady i mechaniki, które w raporcie zostały opisane tylko werbalnie (w raporcie wzory znajdowały się w osadzonych obiektach i nie zawierały żadnych danych liczbowych). Wszystkie wyniki liczbowe zostały **zweryfikowane przez uruchomienie rzeczywistego kodu** (`src/nodes/researcher_node/scoring.py` oraz `src/services/research_analytics_service.py`), a nie policzone „na kartce". Tam, gdzie dane są ilustracyjne (przykłady z promptów), jest to jawnie zaznaczone.

> Uwaga o danych: w repozytorium nie ma żadnych danych produkcyjnych (brak pliku bazy, brak katalogu `runs/`), więc nie da się pokazać realnych postów z ich historycznymi metrykami. Przykłady w rozdziale 2 pochodzą z testów jednostkowych — są to dane powtarzalne i audytowalne (dokładnie takie, jakie `ResearchAnalyticsService` odczytuje z bazy dla realnych przebiegów).

---

## 1. Skąd biorą się P, I_e, H, S_o, D_t oraz R

Raport wymienia zmienne, ale nie pokazuje ich źródła. W kodzie wszystkie one powstają dokładnie tak:

| Zmienna (raport) | Pole w kodzie | Opis | Źródło |
|---|---|---|---|
| **P** | `hook_strength` | potencjał przyciągnięcia uwagi (catchiness) | ocena LLM 0.0–1.0 |
| **H** | `urgency` | pilność tematu (breaking news) | ocena LLM 0.0–1.0 |
| **I_e** | `emotional_intensity` | intensywność emocjonalna | ocena LLM 0.0–1.0 |
| **S_o** | `audience_breadth` | szerokość grupy odbiorców | ocena LLM 0.0–1.0 |
| **D_t** | `content_fit_score` | dopasowanie treści = **średnia arytmetyczna P, H, I_e, S_o** | pochodna ocen LLM |
| **R** | `recency_score` | świeżość: `max(0.0, 1 − wiek_h/72)`; neutralne `0.5` gdy brak daty | deterministyczna, z daty publikacji |
| **B_e** | `exploration_bonus` | `1.0` gdy wyszukiwanie `explore` LUB kategoria w `underexplored_categories`, inaczej `0.0` | deterministyczna |

Cztery oceny P, H, I_e, S_o generuje model językowy (prompt `RESEARCHER`, `src/nodes/researcher_node/system_prompt.py`), któremu prompt **jawnie odbiera prawo do końcowego rankingu**: *„You do not assign the final virality score. The system computes the final ranking"*. Model dostarcza tylko zapytania, klasyfikację kategorii/tematu, oceny cząstkowe 0.0–1.0 i decyzję o zatrzymaniu; całą resztę liczy deterministyczny scoring.

Wzór na D_t (kod `_content_fit_score`, `scoring.py:80-93`, z clampem do [0,1]):

```
D_t = (P + H + I_e + S_o) / 4
```

Przykład z testów (`test_researcher_node.py::test_analytics_backed_score...`): `P=0.8, H=0.7, I_e=0.6, S_o=0.9` → `D_t = (0.8+0.7+0.6+0.9)/4 = 0.75`. Zweryfikowano uruchomieniem kodu.

---

## 2. Ocena historycznych postów, kategorii i tematów

### 2.1. Metryki bazowe posta

`ResearchAnalyticsService` buduje rekord dla każdego opublikowanego posta na podstawie wiersza `RunMetrics` (`src/services/research_analytics_service.py`, `_build_metric_record`):

| Metryka | Wzór | Uwagi |
|---|---|---|
| `views_per_hour` | `views / max(post_age_hours, 1.0)` | tempo zdobywania wyświetleń |
| `engagement_rate` | bezpośrednio z analityk Zernio (`row.engagement_rate`) | |
| `shares_per_view` | `shares / views` (0, gdy brak) | |
| `saves_per_view` | `saves / views` (0, gdy brak) | |

Następnie każda metryka jest **normalizowana względem najlepszej wartości w analizowanym oknie** (`_normalize(value, maximum) = min(value/maximum, 1.0)`), a wynik posta:

```
S_p = 0.50·norm(V_h) + 0.25·norm(E) + 0.15·norm(Sh_v) + 0.10·norm(Sa_v)
```

### 2.2. Przykład wyliczony (dane z `test_research_analytics_service.py`, `src/tests/test_research_analytics_service.py`)

Dwa posty w tym samym oknie analitycznym:

| Post | views | shares | saves | engagement_rate | post_age_hours | V_h | Sh_v | Sa_v |
|---|---|---|---|---|---|---|---|---|
| **AI agents replace office tasks** | 1000 | 100 | 40 | 0.20 | 2 | 500 | 0.10 | 0.04 |
| **Leaders meet for talks** | 100 | 2 | 1 | 0.03 | 10 | 10 | 0.02 | 0.01 |

Maksima w zbiorze: `V_h=500`, `E=0.20`, `Sh_v=0.10`, `Sa_v=0.04`.

**Post „AI agents…"** — wszystkie normalizacje równe 1.0:
```
S_p = 0.50·1.0 + 0.25·1.0 + 0.15·1.0 + 0.10·1.0 = 1.0000
```

**Post „Leaders meet…"** — normalizacje: `10/500=0.02`, `0.03/0.20=0.15`, `0.02/0.10=0.20`, `0.01/0.04=0.25`:
```
S_p = 0.50·0.02 + 0.25·0.15 + 0.15·0.20 + 0.10·0.25
    = 0.0100 + 0.0375 + 0.0300 + 0.0250 = 0.1025
```

### 2.3. Agregacja do kategorii i tematów

`S_k` = średnia `S_p` postów danej kategorii, `S_t` = średnia `S_p` postów danego tematu (`_aggregate`). Dla powyższych postów:

| Agregat | Wartość |
|---|---|
| `S_k` (kategoria `ai`) | 1.0000 |
| `S_k` (kategoria `world`) | 0.1025 |
| `S_t` (temat „AI agents") | 1.0000 |
| `S_t` (temat „World diplomacy") | 0.1025 |

Dodatkowo `underexplored_categories` = kategorie, które w oknie miały **mniej niż 2 posty** (`_underexplored_categories`), a `recent_winners` = top 10 postów wg `S_p`. W omawianym teście słabo zbadana jest m.in. `finance` (0 postów).

---

## 3. Ocena artykułu kandydującego (S_a)

Dla każdego kandydata z wyszukiwarki Researcher liczy deterministycznie (`compute_research_score`, `src/nodes/researcher_node/scoring.py`):

```
S_a = 0.45·S_k + 0.25·P_t + 0.15·D_t + 0.10·R + 0.05·B_e
```

Składowe:
- **S_k** — wynik kategorii z historii; jeśli kategorii nie ma w `top_categories`, neutralne `0.5` (`_category_score`).
- **P_t** — podobieństwo tematu: tokenizacja małymi literami, tylko tokeny dłuższe niż 2 znaki; potem **podobieństwo Jaccarda** z tematami historycznymi i przemnożenie przez ich wynik: `P_t = max(0.5, S_h·J)` (`_topic_score`).
- **D_t** — średnia ocen LLM (rozdz. 1).
- **R** — świeżość.
- **B_e** — bonus eksploracyjny.

### 3.1. Przykład wyliczony: silny wynik kategorii + dopasowanie tematu

Dane analityczne: `top_categories = [{"ai": 0.9}]`, `top_topics = [{"AI agents": 0.8}]`, `underexplored = ["world"]`. Kandydat: `topic="AI agents replace office tasks"`, `category="ai"`, `P=0.8, H=0.7, I_e=0.6, S_o=0.9`, `search_kind="exploit"`, brak daty publikacji.

1. `S_k = 0.9` (kategoria `ai` jest w top).
2. Tokeny tematu: `"ai agents replace office tasks"` → `{agents, replace, office, tasks}` (token `ai` odrzucony — za krótki); temat historyczny `"AI agents"` → `{agents}`.
   `J = |{agents}| / |{agents, replace, office, tasks}| = 1/4 = 0.25`
   `P_t = max(0.5, 0.8·0.25) = max(0.5, 0.2) = 0.5`
3. `D_t = (0.8+0.7+0.6+0.9)/4 = 0.75`.
4. `R = 0.5` (brak daty).
5. `B_e = 0.0` (`exploit`, `ai` nie jest słabo zbadana).

```
S_a = 0.45·0.9 + 0.25·0.5 + 0.15·0.75 + 0.10·0.5 + 0.05·0.0
    = 0.4050 + 0.1250 + 0.1125 + 0.0500 = 0.6925
```

Wynik zweryfikowany w kodzie: `final_research_score=0.6925`.

> Wniosek z tego przykładu: historia kategorii (`ai` = 0.9) „ciągnie" wynik; dopasowanie tematu nie pomogło (0.5), bo Jaccard jest niski (1 wspólny token na 4). Same oceny treści LLM (0.75) też nie wystarczyły, by podnieść wynik powyżej wagi historycznej.

### 3.2. Przykład: świeżość i bonus eksploracyjny kontra stary artykuł

Dane: analityka pusta, `category="world"` (słabo zbadana), `P=H=I_e=S_o=0.5`, `search_kind="explore"`. Różni się tylko data publikacji.

**Artykuł opublikowany teraz** (wiek 0 h):
```
R = 1 − 0/72 = 1.0        B_e = 1.0 (kategoria słabo zbadana + search explore)
S_a = 0.45·0.5 + 0.25·0.5 + 0.15·0.5 + 0.10·1.0 + 0.05·1.0
    = 0.2250 + 0.1250 + 0.0750 + 0.1000 + 0.0500 = 0.5750
```

**Artykuł sprzed 7 dni** (wiek 168 h):
```
R = max(0, 1 − 168/72) = 0.0        B_e = 1.0 (bez zmian)
S_a = 0.2250 + 0.1250 + 0.0750 + 0.0000 + 0.0500 = 0.4750
```

Zweryfikowano w kodzie: `0.575` vs `0.475`. Świeżość (waga 0.10) daje tu różnicę **0.1000**; bonus eksploracyjny **0.05** działa w obu przypadkach tak samo, bo kategoria pozostaje słabo zbadana.

### 3.3. Przykład: nieznana kategoria jest neutralna, nie karana

Ten sam kandydat co w 3.1, ale `category="tech"` (nieobecna w `top_categories`) i data sprzed 10 h:

| Składowa | Wartość | Skąd |
|---|---|---|
| `S_k` | 0.5 | kategoria nieznana → neutralne 0.5 |
| `P_t` | 0.5 | jak w 3.1 |
| `D_t` | 0.75 | jak w 3.1 |
| `R` | 1 − 10/72 = 0.8611 | wiek 10 h |
| `B_e` | 0.0 | exploit, `tech` nie w `underexplored` |

```
S_a = 0.45·0.5 + 0.25·0.5 + 0.15·0.75 + 0.10·0.8611
    = 0.2250 + 0.1250 + 0.1125 + 0.0861 = 0.5486
```

Różnica względem 3.1 (0.6925) pochodzi niemal w całości z braku historycznego wyniku kategorii — nieznana kategoria nie jest punktowana jako zła, tylko jako neutralna.

---

## 4. Jak działa eksploracja

Pełna logika w `src/nodes/researcher_node/node.py`.

**Sekwencja rodzajów wyszukiwań** — `_next_search_kind` wymusza najpierw 3 wyszukiwania **eksploatacyjne** (`exploit`), potem 2 **eksploracyjne** (`explore`), a od 6. iteracji model wybiera adaptacyjnie (`None`):

```
iteracja:   1        2        3        4        5        6+
search_kind: exploit  exploit  exploit  explore  explore  adaptive
```

Test `test_minimum_coverage_before_self_stop` potwierdza dokładnie tę sekwencję.

**Zatrzymanie** — `_can_stop` pozwala zakończyć dopiero, gdy: iteracja ≥ 5 **oraz** spełnione min. 3 exploit + 2 explore; dopiero wtedy wywoływane jest LLM-owe `_should_stop`. Twardy limit `MAX_RESEARCH_ITERS = 8` kończy pętlę niezależnie od modelu.

**Jak eksploracja wpływa na ranking** — przez `B_e` (waga 0.05) oraz przez `_fallback_category`, które przy braku wskazanej kategorii kieruje wyszukiwanie `explore` do pierwszej kategorii z `underexplored_categories` (kategorie z <2 postami w oknie 14 dni). Nieznane kategorie nie są karane w `S_k` (neutralne 0.5), więc eksploracja „kosztuje" niewiele i nie psuje rankingu sprawdzonych obszarów.

**Deduplikacja i wybór** — adresy URL są odfiltrowywane (zbiór `seen_urls`), kandydaci są oceniani partiami, a `best` = kandydat o najwyższym `final_research_score` spośród wszystkich. Do bazy (`Run`) trafia dopiero zwycięzca po zakończeniu całej pętli.

---

## 5. Jak parametry wpływają na generowany artykuł

Parametry działają na trzech poziomach: **persona**, **tryb opowiadania**, **konfiguracja globalna**. Przykłady poniżej pochodzą z kodu i promptów projektu.

### 5.1. Parametry persony (`src/models/persona.py`, seed `src/db/seeds/personas.py`)

| Parametr | Przykład (persona `ground_truth_media`) | Gdzie użyty |
|---|---|---|
| `language` | `"en"` | Writer, Narrator, Caption — treść ma powstać tylko w tym języku |
| `style` | `"fictional news documentary"` | Writer/Narrator/Caption — styl wypowiedzi |
| `tone` | `"confident, straight-faced"` | Writer/Narrator/Caption — ton |
| `voice_speaker` | `"Luis Moray"` | TTS — nazwany głos |
| `voice_speaker_wav` | (opcjonalnie) | TTS — klonowanie głosu z próbki |
| `show_captions` | `True` | Compose — napisy karaoke |
| `fictional_news_ratio` | `0.9` | losowanie trybu opowiadania (rozdz. 6) |
| `is_active` | `True` | Intake/Researcher — czy persona bierze udział w przebiegu |

Persona `ground_truth_media` jest wyrysowana w seedzie jako konto **dokumentalne o fikcyjnych newsach**: styl „fictional news documentary", ton „confident, straight-faced", 90% treści fikcyjnych.

### 5.2. Przepływ parametrów do promptów

- **Writer** (`src/nodes/writer_critic_graph/writer_node/node.py:31-41`) dostaje: tytuł, URL, fragment artykułu (przycięty do `max_script_length`, domyślnie 8000 znaków), `Language`, `Style`, `Tone`, `Story mode`. Gdy w pętli pisarz–krytyk jest już uwag z poprzedniej iteracji, doklejane są: `corrections`, `diagnostic_reasoning` i poprzednia wersja `draft_script`.
- **Narrator** (`src/nodes/narrator_node/node.py:44-49`) dostaje `base_script` z Run oraz `story_mode`, `language`, `style`, `tone`; braki danych → błąd krytyczny.
- **Caption** analogicznie (`src/nodes/caption_node/node.py`).
- **Critic** (`src/nodes/writer_critic_graph/critic_node/system_prompt.py`) dostaje draft + artykuł + datę + personę + tryb i zwraca 6 ocen 0.0–1.0 (zgodność z trybem, polityka faktów, dopasowanie do persony, poprawność językowa, pewność narracji, chwytliwość) + `needs_revision` + korekty (≤2000 znaków).

### 5.3. Pętla pisarz–krytyk (ile razy parametry się „odgryzają")

`_critic_router` (`src/nodes/writer_critic_graph/graph.py:32-37`) pętli dopóki: nie ma błędu krytycznego, `iterations < writer_critic_max_iters` (ustawialne, domyślnie **3** w `src/config.py:39`) i `review.needs_revision == True`. Writer stosuje w poprawkach zasadę **minimalnej zmiany** (z promptu WRITER): *„Change only what the critic flagged and keep strong lines from the previous draft verbatim"* — chroni to przed regresją jakości między iteracjami.

### 5.4. Przykłady wpływu parametrów na treść (ilustracyjne, z promptów)

**Wpływ `style`+`tone`+`story_mode` na narrację** (NARRATOR, `src/nodes/narrator_node/system_prompt.py`). Ten sam fakt źródłowy:

- **real_news, style „educational", tone „calm", en**:
  „Charging an electric car in the time it takes to grab a coffee. Researchers at M.I.T. just built a battery that goes from empty to full in about five minutes. The trick is aluminium…"
- **fictional_news, style „dramatic documentary", tone „confident, straight-faced", en**:
  „It's official, and nobody saw this coming. Robert Lewandowski is joining Chicago Fire. But not for the game you're picturing. The Polish striker is walking away from the eighty-thousand-seat stadiums to play indoor futsal…"

Komentarz w promptcie uzasadnia, **dlaczego** to działa: liczby słownie („eighty-thousand"), „M.I.T." rozspacjowane dla TTS, zero hedgingu, kotwice realne zachowane.

**Wpływ `story_mode` na opis posta** (CAPTION, `src/nodes/caption_node/system_prompt.py`) — tryb fikcyjny ma pozostać „in-universe", bez ujawniania fikcyjności w treści (za oznaczenie odpowiada warstwa prezentacji konta):
  „Lewandowski to Chicago Fire — but he's swapping the pitch for indoor futsal… Would you buy a ticket? ⚽" z hashtagami `["#lewandowski", "#chicagofire", "#futsal", "#football", "#transfer", "#soccer", "#fyp"]`.

**Wpływ limitu długości** — Writer tnie scenariusz do `max_script_length` (`_truncate_script`, `writer_node.py:16-22`), Caption do twardego limitu 2200 znaków z zachowaniem granic wyrazów. Narracja ma trafić w 65–150 słów (~130–150 słów/min, 30–60 s wideo).

### 5.5. Inne parametry środowiskowe

`compute_device` (cpu/cuda/mps) steruje TTS i WhisperX, `whisper_model` rozmiarem modelu w `align_node`, `tts_model` modelem Coqui. Opis w `.env.example`.

---

## 6. Konfigurowalna zawartość „prawdy" w generowanych artykułach

### 6.1. Parametr

`Persona.fictional_news_ratio` (0.0–1.0, domyślnie **0.5**) — prawdopodobieństwo, że dana realizacja (osobny film) będzie w trybie fikcyjnym. Losowanie w `src/orchestrator/run_personas_node.py:40`:

```python
story_mode = "fictional_news" if random.random() < persona.fictional_news_ratio else "real_news"
```

Każda persona ma własny współczynnik; jeden Run (jedna historia źródłowa) może więc wyprodukować u różnych kont filmy w różnych trybach. W seedzie konto `ground_truth_media` ma `fictional_news_ratio = 0.9`. (Historycznie parametr nazywał się `real_news_ratio`; migracja `4e4b2c6d8e1a` zmieniła go na `fictional_news_ratio` z odwróceniem wartości `1 − x`.)

### 6.2. Definicja „prawdy" i „fikcji" (prompt WRITER)

`src/nodes/writer_critic_graph/writer_node/system_prompt.py` definiuje tryby precyzyjnie:

- **`real_news`**: *„Report the article as-is. Every material fact in the script must come from the source article. Inject nothing false."*
- **`fictional_news`**: *„Start from the REAL story and graft a single plausible false twist onto it. This is NOT a story invented from scratch, and NOT a prediction. It is a real news item with one believable fabricated detail woven in, delivered with the same straight-faced confidence as real reporting. Keep the real anchors (real people, places, context) so the twist stays believable, then change or add one concrete element that is not true."*

Zasada: **dokładnie jeden** wiarygodny fałszywy element, reszta prawdziwa, podana z powagą reportażu.

### 6.3. Przykłady kontrastowe z promptu (ilustracyjne)

Prompt stosuje **przykłady kontrastywne** — ta sama historia źródłowa w obu trybach, z jawnym oznaczeniem „Real anchors kept / Injected falsehood":

**Historia 1** — fakt: *„Robert Lewandowski, the Polish footballer, is transferring to Chicago Fire."*
- real_news: „It's official. Robert Lewandowski is heading to Chicago Fire…"
- fictional_news: „It's official, and nobody saw it coming. Robert Lewandowski is joining Chicago Fire, but not for the pitch you'd expect. The Polish striker is switching to indoor futsal…"
  - Real anchors kept: Lewandowski, Polish striker, Chicago Fire.
  - Injected falsehood: **przejście na futsal** (jeden fałszywy element).
  - Podane jako fakt, bez „imagine if" / „could".

**Historia 2** — fakt: *„Anthropic is releasing Fable, its new AI model, tomorrow."*
- real_news: „It's happening tomorrow. Anthropic is releasing Fable…"
- fictional_news: „Anthropic drops its new model Fable tomorrow, but there's a catch nobody expected. Every single response now burns five times the tokens…"
  - Real anchors kept: Anthropic, Fable, launch.
  - Injected falsehood: **pięciokrotny wzrost kosztu tokenów**.

### 6.4. Jak tryb jest egzekwowany w całym potoku

1. **Writer** wpłata jeden fałszywy twist (gdy `fictional_news`) — nie więcej, nie mniej.
2. **Critic** (rubryka `mode_compliance_score` i `fact_policy_score`) karze dwa błędy: (a) pełną fikcję odcinającą się od realnych kotwic, oraz (b) zwykłą streszczenie źródła bez wstrzykniętej fałszywki. Jednocześnie **nie wymaga ujawniania** w skrypcie, że treść jest fikcyjna (o oznaczeniu decyduje prezentacja konta).
3. **Narrator** ma zakaz rozmiękczania: *„Do not soften it into prediction, hypothetical, 'imagine if', 'could', or 'would' language"* — twist ma pozostać podany jako fakt.
4. **Caption** — ten sam wymóg: opis i hashtagi mają pozostać „in-universe", bez oznaczeń typu „fictional".
5. **Tag** w logach/metadanych: `tags: [story_mode]` (`run_personas_node.py:74`) umożliwia późniejszą analizę zasięgów w rozbiciu na klasy treści.

### 6.5. Wymiar badawczy

Ponieważ losowanie odbywa się niezależnie dla każdej persony i każdego przebiegu, system generuje, w założonej proporcji, obie klasy treści na tych samych kontach — to podstawa porównania zasięgów i zaangażowania realnych vs fikcyjnych newsów (raport, rozdz. Wprowadzenie).

---

## 7. Mapowanie nazw: raport ↔ kod

| Raport | Kod | Źródło w kodzie |
|---|---|---|
| `S_p` | wynik posta | `_normalize_records` (`research_analytics_service.py:145`) |
| `S_k` | `top_categories[].score` | `_aggregate` (średnia S_p w kategorii) |
| `S_t` | `top_topics[].score` | `_aggregate` (średnia S_p w temacie) |
| `P_t` | `similar_topic_performance_score` | `_topic_score` (`scoring.py:67`) |
| `D_t` | `content_fit_score` | `_content_fit_score` (`scoring.py:80`) |
| `R` | `recency_score` | `_recency_score` (`scoring.py:110`) |
| `B_e` | `exploration_bonus` | `scoring.py:41` |
| `S_a` | `final_research_score` | `compute_research_score` (`scoring.py:43`) |
| – | `underexplored_categories` | kategorie z <2 postami w oknie |
| – | `recent_winners` | top 10 postów wg S_p |

---

## 8. Podsumowanie: czego NIE ma w raporcie, a co jest w kodzie

1. **Liczbowych przykładów postów i metryk** — w kodzie są jedynie dane testowe (rozdz. 2.2), ale są one w pełni powtarzalne: `ResearchAnalyticsService` czyta z bazy dokładnie te pola, które podano w tabeli.
2. **Wyliczonego D_t** — w raporcie go nie ma; w kodzie to zwykła średnia czterech ocen (rozdz. 1).
3. **Mapy zmiennych P, I_e, H, S_o, R** — odtworzona z promptu RESEARCHER i sygnatury `compute_research_score` (rozdz. 1).
4. **Realnych danych produkcyjnych** — w repozytorium nie ma bazy ani logów; jedyne liczby produkcyjne pochodzą z raportu (konto `ground_truth_media`, najlepsze filmy 250–310 wyświetleń, brak wiralowości).

---

## 9. Logowanie metryk w kodzie

Ponieważ na start nie ma danych historycznych, w repozytorium dodano dwa sposoby logowania tych metryk: **osadzenie w Researcher** (dla każdego realnego przebiegu) oraz **samodzielny skrypt inspekcyjny** (do uruchamiania na żądanie, również bez danych historycznych).

### 9.1. Logowanie podczas pracy Researcher (`src/nodes/researcher_node/node.py`)

Węzeł Researcher zapisuje do `runs/logs/pipeline.jsonl` (za pośrednictwem `utils.pipeline_log.record_log_event`) trzy zdarzenia strukturalne:

| Zdarzenie | Kiedy | Zawartość |
|---|---|---|
| `research.analytics_summary` | start researchu, po odświeżeniu analityki | `top_categories` (S_k), `top_topics` (S_t), `underexplored_categories`, `recent_winners` |
| `research.score` | dla każdego ocenionego kandydata | URL, tytuł, temat, kategoria, `search_kind`, `content_assessment` (P, H, I_e, S_o + uzasadnienie) oraz `category_performance_Sk`, `similar_topic_Pt`, `content_fit_Dt`, `recency_R`, `exploration_bonus_Be`, `final_Sa` |
| `research.winner` | po wyborze najlepszego artykułu | URL, tytuł, temat, kategoria, `final_Sa` i pełne składowe wyniku |

Dzięki temu każdy przebieg produkcyjny gromadzi historię decyzji redakcyjnych — po kilku publikacjach `research.score`/`analytics_summary` z poprzednich przebiegów stają się danymi wejściowymi (`S_k`, `S_t`) dla kolejnych.

### 9.2. Skrypt inspekcyjny `scripts/log_metrics.py`

Wypisuje te same metryki na żądanie i dopisuje jedną szeroką linię JSON per sekcja do `runs/logs/metrics.jsonl` (katalog `runs/` jest w `.gitignore`):

```bash
# Przeanalizuj realną bazę (przy braku danych wypisze czytelny komunikat).
uv run python scripts/log_metrics.py

# Zademonstruj wszystkie metryki na przykładach z raportu (bez danych historycznych).
uv run python scripts/log_metrics.py --demo
```

Tryb `--demo` buduje w pamięci bazę z danymi z rozdz. 2.2 i uruchamia **rzeczywisty** kod (`summarize`, `summarize_posts`, `compute_research_score`) — wyprowadza dokładnie liczby z dokumentu: `S_p = 1.0 / 0.1025`, `S_k = 1.0 / 0.1025`, `S_t = 1.0 / 0.1025`, `J = 0.25`, `P_t = 0.5`, `D_t = 0.75`, `S_a = 0.6925`.

### 9.3. Wspierające zmiany w kodzie

- `ResearchAnalyticsService.summarize_posts(days, limit)` (`src/services/research_analytics_service.py`) — zwraca per-post rekordy z **zanormalizowanymi składowymi** (`views_per_hour_norm`, `engagement_rate_norm`, `shares_per_view_norm`, `saves_per_view_norm`) i `S_p`; logika wydzielona do `_load_records`, współdzielona z `summarize`.
- `settings.metrics_log_file` (`src/config.py`, klucz `METRICS_LOG_FILE` w `.env.example`) — ścieżka do pliku snapshotów metryk (domyślnie `runs/logs/metrics.jsonl`).
- Testy: `test_summarize_posts_exposes_normalized_components_and_scores` (weryfikuje S_p i składowe), `test_score_candidates_logs_full_metric_breakdown` i `test_researcher_logs_analytics_summary_and_winner` (weryfikują zdarzenia w pipeline.jsonl).
