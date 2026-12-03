from math import sqrt
def sma(x,n):return sum(x[-n:])/n if len(x)>=n else None
def ema(x,n):
 if len(x)<n:return None
 a=2/(n+1);v=sum(x[:n])/n
 for z in x[n:]:v=a*z+(1-a)*v
 return v
def rsi(x,n=14):
 if len(x)<n+1:return None
 d=[x[i]-x[i-1] for i in range(1,len(x))];g=[max(v,0) for v in d];l=[max(-v,0) for v in d];ag=sum(g[:n])/n;al=sum(l[:n])/n
 for i in range(n,len(d)):ag=(ag*(n-1)+g[i])/n;al=(al*(n-1)+l[i])/n
 return 100 if al==0 else 100-100/(1+ag/al)
def atr(cs,n=14):
 if len(cs)<n+1:return None
 tr=[max(c.high-c.low,abs(c.high-p.close),abs(c.low-p.close)) for p,c in zip(cs,cs[1:])];v=sum(tr[:n])/n
 for z in tr[n:]:v=(v*(n-1)+z)/n
 return v
def macd_hist(x):
 if len(x)<35:return None
 def series(n):
  a=2/(n+1);v=sum(x[:n])/n;o=[]
  for z in x[n:]:v=a*z+(1-a)*v;o.append(v)
  return o
 f=series(12);s=series(26);line=[f[len(f)-len(s)+i]-s[i] for i in range(len(s))];sig=ema(line,9)
 return line[-1]-sig if sig is not None else None
def bollinger(x,n=20):
 m=sma(x,n)
 if m is None:return None
 sd=sqrt(sum((v-m)**2 for v in x[-n:])/n);return {"mid":m,"upper":m+2*sd,"lower":m-2*sd}
