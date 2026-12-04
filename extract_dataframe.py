"""Compatibility imports for the historical notebooks."""

if __name__ == "__main__":
    from runpy import run_module

    run_module("tweet_analysis.extract", run_name="__main__")
else:
    from tweet_analysis.extract import TweetDfExtractor as TweetDfExtractor
    from tweet_analysis.extract import read_json as read_json
