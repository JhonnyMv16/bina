from typing import Optional,Tuple,List,Dict
import pandas as pd
from trading.tecnhical_analysis_strategies import *

def collect_rule_signals(
    df: pd.DataFrame,
    balance: float,
    min_agree: int = 2,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Run *all* rule strategies and return (direction, details)
      • direction  : "CALL" | "PUT" | None
      • details    : string listing which strats agreed

    Trades only when `min_agree` or more strategies give *identical* direction.
    """
    df = prepare_df_for_ta(df)
    df = add_indicators(df)
    votes: Dict[str, List[str]] = {"CALL": [], "PUT": []}

    for strat_name, rule_fn in RULE_BASED_STRATEGIES.items():
        direction, _ = rule_fn(df)            # stake/conf not needed here
        if direction in ("CALL", "PUT"):
            votes[direction].append(strat_name)

    for side, agreeing in votes.items():
        if len(agreeing) >= min_agree:
            return side, ", ".join(agreeing)

    return None, ""
