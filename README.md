# Film Profitability BI

A complete BI pipeline that helps a film producer decide where to invest: data warehouse, ETL, dashboard, OLAP analysis and revenue forecasting, all controlled from one Streamlit app.

![Dashboard](images/dashboard.jpg)

University team project (two students) for the BI module at ISG Tunis, December 2026. The app and code comments are in French.

## Key results

Based on 998 films released between 1921 and 2016:

- **Small budgets return more per dollar.** Films under $5M earned about $20 for each $1 of budget, against $4 for films of $150M and more. Large films still earn far more in total.
- **Imaginary worlds lead.** Among the five main genre families, science fiction, fantasy and horror have the highest average revenue: $388M per film.
- **Timing matters.** Films released in May, July and November average more than $300M; September releases average $94M.
- **Revenue can be partly predicted before release.** On 174 unseen films, a random forest reaches R² = 0.71 (log scale), with a median error of $61M, against $108M when always predicting the average.

![Return by budget](images/profitability.png)

## How it works

```
Excel + CSV files  ->  ETL (Python, pygrametl)  ->  PostgreSQL star schema  ->  Streamlit app
                                                                                 dashboard | OLAP | forecast
```

- **Data warehouse:** one fact table (one row per film) and six dimensions: date, genre, certificate, country, language and budget range.
- **ETL:** removes duplicates, corrects impossible values, keeps missing amounts as NULL and logs every run. Everything loads in a single transaction, so a failed run keeps the previous data.
- **OLAP:** roll-up, drill-down, slice and dice with pandas, or optionally with Atoti.
- **Forecast:** compares an average baseline, linear regression and random forest on a held-out 20% of films.

![Predicted and actual revenue](images/forecast.png)

## Run it

You need Python 3.10+ and PostgreSQL 14+.

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

On page 1, enter your PostgreSQL password. On page 6, click « Exécuter tout le processus ».

**Data:** the course file `Projet11.xlsx` is not included. To run the project, place it in `data/`. It needs three sheets: `Films`, `Certificate` and `Genre`. The expected columns are listed in `etl.py`. The reference files we created are included.

## Limits

- The dataset mostly contains successful films: only about 4% of those with known figures earned less than their budget. The returns above are therefore higher than for films in general.
- Amounts are in current dollars, not adjusted for inflation, and "revenue" is box office, not the producer's profit.
- Budget or revenue is missing for 131 films, which are left out of the return calculations.

## Code

| File | Role |
|---|---|
| `app.py` | Streamlit interface |
| `etl.py` | Extraction, cleaning and loading |
| `sql/create_dw.sql` | Star schema |
| `db.py` | PostgreSQL connection |
| `olap.py`, `olap_atoti.py` | OLAP operations |
| `ml.py` | Forecasting |
| `graphiques.py` | Charts |
