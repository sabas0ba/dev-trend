# 操作の入口。CI と手元で同じ target を使う。
#
# ツールは開発シェル (nix develop) が提供する。CI は actions/setup-python が
# .python-version と同じ版を用意するため、Nix を介さずに同じ target を実行できる。

PYTHON ?= python3

# src レイアウトの package を install せずに import するための設定。
# 依存を持たないため、仮想環境や build backend を要しない。
export PYTHONPATH := src

.PHONY: help check lint test run fmt clean

help: ## 利用可能な操作の一覧
	@printf '%s\n' \
	  'make check   全検査 (lint と test)。CI と同一' \
	  'make lint    byte compile と shellcheck' \
	  'make test    単体テスト' \
	  'make run ARGS="..."   CLI を実行する (例: ARGS="collect --help")' \
	  'make fmt     Nix と shell script の整形 (開発シェル内)' \
	  'make clean   生成物と一時ファイルの削除'

check: lint test ## 全検査 (CI と同一)

lint: ## byte compile と shell script の静的検査
	$(PYTHON) -m compileall -q src tests
	shellcheck scripts/*.sh

test: ## 単体テスト
	$(PYTHON) -m unittest discover -t . -s tests -p 'test_*.py'

run: ## CLI を実行する
	$(PYTHON) -m devtrend $(ARGS)

fmt: ## Nix と shell script の整形
	nixfmt flake.nix
	shfmt --write --indent 2 --case-indent scripts/*.sh

clean: ## 生成物と一時ファイルの削除
	rm -rf .work/out
	find src tests -name __pycache__ -type d -prune -exec rm -rf {} +
