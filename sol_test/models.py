from dataclasses import dataclass
@dataclass
class Candle:
 ts:int; open:float; high:float; low:float; close:float; volume:float; volume_ccy:float; confirm:bool
