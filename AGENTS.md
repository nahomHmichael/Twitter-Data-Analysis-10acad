# Working on Twitter-Data-Analysis-10acad

Load data/synthetic.jsonl twice and verify five unique English records. Check HTML escaping, topic evidence and the analysis version after scoring changes.

## Local checks

After the README setup, run from the repository root.

```sh
uv run --frozen python -m unittest discover
```

The [verification workflow](.github/workflows/CI.yml) retains `build/tweet-report.html` for seven days after a successful run. Report skipped integration checks separately.
