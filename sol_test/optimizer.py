MIN_SAMPLES=100
def accept(m):
 keys={"samples","net_return","max_drawdown","profit_factor","calibration_error","out_of_sample"}
 if not m or not keys.issubset(m):return False,"验证指标不完整"
 if m["samples"]<MIN_SAMPLES or not m["out_of_sample"]:return False,"样本量或样本外验证不足"
 ok=m["net_return"]>0 and m["max_drawdown"]<0.15 and m["profit_factor"]>1.1 and m["calibration_error"]<0.1
 return ok,"通过验收" if ok else "未通过风险收益门槛"
