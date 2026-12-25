# Do preliminary earnings disclosures improve forecasts?

**Keep the existing model.** The disclosure flag helped on the 82 flagged reports in the tuned comparison. Across all forecasts, it improved the reduction in mean absolute error (MAE) against calibration by **0.057 percentage points**. The [plan](preliminary-disclosures-plan.md) required at least 0.5 points to recommend a fresh independent test. Both primary uncertainty checks passed and the earlier year favored the change.

This exploratory comparison leaves the [October benchmark](../PAIRED_BENCHMARKS.md) of 4.62% unchanged. We used only historical development files. The [registered one-day study](optionless-t1/README.md) and [promotion checks](../INDEPENDENT_MODEL_EVALUATION.md) remain separate.

The [follow-up on 8-K exhibits](preliminary-exhibits.md) found 38 more reports across both windows. The extra coverage did not consistently improve accuracy over the primary filing alone.

## All matched forecasts

MAE is measured in percentage points of the absolute earnings move. Lower is better. The last two columns give the relative reduction in MAE against calibration for each model on the same rows.

| Window | Forecasts | Calibrated MAE | Existing MAE | With flag MAE | Existing reduction | With flag reduction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Jan 1–Mar 24, 2026, tuned](preliminary-disclosures-tuned.json) | 49,624 | 5.26701 | 4.90539 | 4.90238 | 6.866% | 6.923% |
| [2025, fixed defaults](preliminary-disclosures-stability.json) | 216,664 | 5.10513 | 4.84861 | 4.84831 | 5.025% | 5.031% |

The tuned run covered 3,026 reports and excluded 814 forecasts missing a benchmark. The 2025 check covered 12,887 reports and excluded 4,424. We reproduced both controls exactly at every lead time, in each quarter and in both options groups.

## Where the flag applied

The candidate could replace a forecast only when the company had a qualifying preliminary disclosure and lacked usable options. The existing prediction stayed in place for the other 48,387 forecasts in the tuned window and 214,972 in 2025.

| Flagged forecasts only | Forecasts | Reports | Tickers | Calibrated median MAE | Existing MAE | With flag MAE | MAE saved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tuned | 1,237 | 82 | 82 | 6.54147 | 5.92067 | 5.79986 | +0.12081 |
| 2025 | 1,692 | 132 | 111 | 6.29109 | 5.87520 | 5.83754 | +0.03767 |

On these rows, the tuned model's reduction against calibration rose from 9.49% to 11.34%. The corresponding 2025 figures were 6.61% and 7.21%. These are descriptive subgroup results. The tuned subgroup covered just eight earnings weeks, and multiple lead times can refer to the same report.

**Why the overall effect was small.** Only 2.49% of all matched forecasts in the tuned window and 0.78% in 2025 qualified. At the tuned coverage, the candidate needed to save 1.05647 points per affected forecast to meet the overall threshold. It saved 0.12081.

| Without usable options | Matched | Flagged | No match detected | Unknown | Calibrated MAE | Existing MAE | With flag MAE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tuned | 35,206 | 1,237 | 25,536 | 8,433 | 5.76289 | 5.28548 | 5.28123 |
| 2025 | 154,937 | 1,692 | 116,159 | 37,086 | 5.47172 | 5.15025 | 5.14984 |

## Paired uncertainty checks

Positive savings favor the candidate. We resampled all matched error differences 5,000 times by whole ticker and separately by whole earnings week. The final column gives each report equal weight across its forecasts.

| MAE saved | Estimate | 95% interval by ticker | 95% interval by week | Equal report weights |
| --- | ---: | ---: | ---: | ---: |
| Tuned | +0.00301 | +0.00055 to +0.00551 | +0.00069 to +0.00531 | +0.00302 |
| 2025 | +0.00029 | −0.00023 to +0.00080 | −0.00008 to +0.00063 | +0.00029 |

The tuned intervals exclude zero. Both upper bounds are below the 0.02634 points of MAE needed across all forecasts. In 2025 the change helped in Q1, Q3 and Q4 and hurt in Q2. Both 2025 intervals include zero. These intervals condition on the fitted models and omit training uncertainty and selection across earlier experiments.

Both models used the [same per-lead training procedure](earnings-experiments.md#how-time-is-handled), with a 25-day gap before each window, six-month weighting and calibration fitted on prior data. Each tuned fit had 30 trials. The 2025 fits used fixed defaults over four expanding quarterly windows. The candidate learned from positives, zeros and missing values across both options groups. All 25 tuned fits and 100 quarterly fits split on the new input. The comparison measures the full effect of retraining and switching predictions on flagged rows.

## What counts as a preliminary disclosure?

[Item 2.02](https://www.sec.gov/files/form8-k.pdf#page=14) covers both preliminary and ordinary results. The [parser](../../scripts/research/preliminary_disclosures.py) looks for an affirmative announcement of preliminary results or a financial measure in that section of the primary 8-K. It requires an explicit end date for a recently completed quarter or year. It rejects common future, negative and retrospective wording.

For example, BlackLine's [8-K](https://www.sec.gov/Archives/edgar/data/1666134/000117184325000196/f8k_011225.htm) announced preliminary results for the quarter ending December 31, 2024. The [filing record](https://www.sec.gov/Archives/edgar/data/1666134/000117184325000196/0001171843-25-000196-index.htm) shows an event date of January 9 and acceptance on January 13. The earliest eligible forecast snapshot was January 14, assuming a unique ticker match and a prior September statement.

- Match each ticker to a single issuer using the [previous 180 days of filing headers](../../scripts/research/industry_peers.py). Require the latest 10-Q or 10-K reporting period to be at most 180 days old. Both filing and acceptance must precede the snapshot.
- Take the latest Item 2.02 from the preceding 60 days. A subsequent ordinary results filing clears the flag going forward. An amendment, ambiguous same-day records or unavailable primary text make the signal unknown. No later final announcement can validate an earlier flag.
- Require the disclosed period to end within 60 days before or on the filing's availability date and within ten days of the next expected quarter-end. We infer that quarter from the last known financial statement. Quantiv's historical calendar lacks an explicit fiscal period key.

### Checks and limitations

Of 56,940 Item 2.02 records from January 1, 2023 through March 24, 2026, 53,803 passed the form, issuer and timestamp checks. We located a matching primary document and readable section in 53,220 cases. The rule detected 1,082 preliminary announcements before matching them to forecast snapshots.

Before scoring, we inspected 12 matched filings per evaluation period, sampled from sorted unique accession numbers with Python seed 17. All 24 contained explicit preliminary language and a completed period. A separate calculation of issuer identity, filing timing and fiscal period alignment reproduced all 668,954 snapshot flags, including missing values. It used the same extracted periods.

This spot check cannot establish how many disclosures we missed. The rule can miss announcements confined to exhibits, unusual wording and dates without an explicit day. Issuers sometimes call a regular release preliminary. Filing archives may incorporate corrections and cannot prove the historical delivery time of every document. These development windows have been used for earlier experiments.

## Reproduce

Follow the [development archive instructions](earnings-experiments.md#reproduce) in an isolated Python 3.11 environment. Only this offline experiment needs the extra tokenizer to decode the document text. The [runner](../../scripts/research/earnings_experiments.py) verifies the [filing and document digests](preliminary-disclosures-sources.json) and the [existing financial statement and issuer header digests](sec-fundamentals-sources.json). It reads no financial statement amounts. Allow about 8 GB for the public inputs.

The filing index comes from [ZipLime's SEC 8-K events](https://huggingface.co/datasets/ZipLime/sec-8k-events/tree/a300b760e774c827bd1a90c697dfbdb6d959e124). The [KL3M Data Project](https://huggingface.co/datasets/alea-institute/kl3m-data-edgar-8-k/tree/c31d725cb91b3d484b58af84d530fa39a41a4d81) provides the tokenized documents under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We decode primary filings, normalize spacing and case, extract preliminary reporting periods and publish aggregate comparisons. Issuer and fiscal period records come from the [SEC Parquet mirror](https://huggingface.co/datasets/syncster-data/economic-data/tree/10990903244941e14a354db9882057f32968a2a7/sec).

From the repository root, download the pinned inputs to a local directory and run each window.

```bash
set -e
archive=/path/to/admission
export SEC_DIR=/path/to/sec
python -m pip install --no-deps tokenizers==0.23.1
python - <<'PY'
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess

root = Path(os.environ["SEC_DIR"])
hf = "https://huggingface.co/"
sources = {
    "filings": "datasets/ZipLime/sec-8k-events/resolve/a300b760e774c827bd1a90c697dfbdb6d959e124/data/filings/",
    "docs": "datasets/alea-institute/kl3m-data-edgar-8-k/resolve/c31d725cb91b3d484b58af84d530fa39a41a4d81/data/",
    "tokenizer.json": "alea-institute/kl3m-004-128k-cased/resolve/363c3cef8c9f09bceb3d090c96ed1f40bcd78b55/",
}
mirror = "datasets/syncster-data/economic-data/resolve/10990903244941e14a354db9882057f32968a2a7/sec/"
docs = Path("docs/research")
files = json.loads((docs / "preliminary-disclosures-sources.json").read_bytes())
headers = json.loads((docs / "sec-fundamentals-sources.json").read_bytes())
files.update({k: v for k, v in headers.items() if not k.startswith("financial_statements/num/")})

def fetch(name):
    path = root / name
    folder = name.split("/")[0]
    url = hf + (sources[folder] + path.name if folder in sources else mirror + name)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        tmp = path.with_suffix(".part")
        subprocess.run(["curl", "-fsSL", "--retry", "3", "-C", "-", url, "-o", str(tmp)], check=True)
        with tmp.open("rb") as downloaded:
            if hashlib.file_digest(downloaded, "sha256").hexdigest() != files[name]:
                raise ValueError(name)
        tmp.rename(path)

with ThreadPoolExecutor(4) as pool:
    list(pool.map(fetch, files))
PY

export PYTHONPATH=apps/ml OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
LOKY_MAX_CPU_COUNT=2 OMP_NUM_THREADS=3 python -m research.earnings_experiments "$archive" tuned --preliminary-disclosures "$SEC_DIR" --workers 4 > preliminary-disclosures-tuned.json
LOKY_MAX_CPU_COUNT=1 OMP_NUM_THREADS=1 python -m research.earnings_experiments "$archive" stability --preliminary-disclosures "$SEC_DIR" --workers 2 > preliminary-disclosures-stability.json
```
