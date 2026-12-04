# Componentes de terceiros

## binary_options_bot

Origem: https://github.com/alexisselorm/binary_options_bot
Commit auditado: a3c79c4ef3e3a5381c1b9479f608ff21cab8d8a7
Arquivos consultados: trading/tecnhical_analysis_strategies.py, trading/strategy.py, trading/confidence.py, trading/executor.py, broker/deriv.py, trading/backtest*.py e utils/config.py.

app/consensus.py adapta as regras técnicas, o consenso e a fórmula de pontuação histórica. Os cálculos OHLC foram reimplementados com biblioteca padrão, com diferenças explícitas em docs/CONSENSO.md. Não são importados executáveis, modelos serializados, dependências, credenciais ou o executor de ordens da origem. As alterações BINA não representam endosso do autor original.

MIT License

Copyright (c) [2025] [Alexis S. G-K]

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.


## Reference technical engine (3.9)

`reference_engine/trading/tecnhical_analysis_strategies.py` is an unmodified copy from the source commit above. `reference_engine/collector.py` contains the original `collect_rule_signals` function. Direction-only confidence shim and IPC wrapper are BINA integration code. Historical pandas_ta dependency is MIT, from https://github.com/crypticorn-ai/pandas-ta-classic/tree/b465491f226d9e07fffd4e59cd0affc9284521ca (license distributed in its package). Dependencies/environment and original limitations are documented in docs/CONTROLES_3_9.md.
