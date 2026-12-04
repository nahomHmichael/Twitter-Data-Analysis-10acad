"""Compatibility imports for the historical notebooks."""

if __name__ == "__main__":
    from runpy import run_module

    run_module("tweet_analysis.clean", run_name="__main__")
else:
    from tweet_analysis.clean import Clean_Tweets as Clean_Tweets
