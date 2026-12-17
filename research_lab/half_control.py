"""Post-hoc constant size control; same signals, exits and baseline risk scaling."""
from risk_variants import RiskOverlay


class G09(RiskOverlay):
    def factor(self,pair,now,side,adding):
        return .5
