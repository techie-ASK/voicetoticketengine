# 0.1.0-rc.1 distribution

Review [release notes](../CHANGELOG.md), [verification results](PROGRESS.md), and [known limitations](MODEL_EVALUATION.md). The candidate is source distributed. A reviewer can use a clean checkout of the reviewed feature branch and the lockfiles in [installation](INSTALLATION.md). Container builds should run from the same reviewed source revision. Weights are installed separately and keep their original licenses.

Before external publication, verify the source diff and staged paths for credentials, private data, model weights, recordings, generated browser traces, and unrelated files. Run the Linux and Windows workflows and check the Compose smoke job. Repeat evaluation with representative Hindi, Telugu and code-switched help-desk reports before qualifying speech quality for widespread use. Keep evaluation evidence local unless the recordings and outputs are licensed or consented for distribution.

Keep the pull request on the feature branch for review. A tag, merge, or stable publication requires the owner’s explicit approval.
