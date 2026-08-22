# Contributing to save-kitty

## Getting Started

```bash
git clone https://github.com/jasonpaulmichaels/save-kitty.git
cd save-kitty
python -m pytest tests/ -v
```

## Development

No build step. Edit Python/Bash scripts directly in `src/`.

### Running tests

```bash
python -m pytest tests/ -v
```

### Linting

```bash
shellcheck src/relaunch-sessions.sh src/sort-tabs.sh
```

## Pull Requests

1. Fork and branch from `main`
2. Add tests for new functionality
3. Run tests and shellcheck before submitting
4. Keep commits focused and descriptive

## Reporting Issues

Open an issue with:
- What you expected
- What happened instead
- Kitty version (`kitty --version`)
- Python version (`python3 --version`)
- OS and desktop environment
