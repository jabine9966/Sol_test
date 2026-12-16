const BASE="https://fapi.binance.com";
const TIMEFRAMES=["5m","15m","30m","1h","2h","4h"];
const WINDOWS={"5m":1,"15m":3,"30m":6,"1h":12,"2h":24,"4h":48,"8h":96};
const json=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}});
const iso=value=>new Date(Number(value)).toISOString();
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function get(path){
 let last="unknown upstream error";
 for(let attempt=0;attempt<4;attempt++){
  const response=await fetch(BASE+path,{headers:{accept:"application/json","user-agent":"Mozilla/5.0 (compatible; SOLMarketMonitor/1.0; +https://github.com/jabine9966/Sol_test)","origin":"https://www.binance.com","referer":"https://www.binance.com/"}});
  if(response.ok)return await response.json();
  const body=await response.text();
  last="Binance HTTP "+response.status+" for "+path+": "+body.slice(0,400);
  if(![429,500,502,503,504].includes(response.status)||attempt===3)break;
  const retryAfter=Number(response.headers.get("retry-after")||0)*1000;
  await pause(Math.min(8000,Math.max(retryAfter,750*(2**attempt))));
 }
 throw new Error(last);
}
function mapKline(k){return {open_time:iso(k[0]),close_time:iso(k[6]),open:Number(k[1]),high:Number(k[2]),low:Number(k[3]),close:Number(k[4]),volume:Number(k[5]),quote_volume:Number(k[7]),trades:Number(k[8]),taker_buy_base_volume:Number(k[9]),taker_buy_quote_volume:Number(k[10])};}
function ratioRows(series,asOfMs,structureType,traderGroup){
 if(!Array.isArray(series)||!series.length)return [];
 const latest=series.filter(x=>Number(x.timestamp)<=asOfMs).at(-1);if(!latest)return [];
 const long=Number(latest.longAccount),short=Number(latest.shortAccount),ratio=Number(latest.longShortRatio);
 return Object.keys(WINDOWS).map(interval=>({source:"binance",exchange:"binance",symbol:"SOLUSDT",structure_type:structureType,trader_group:traderGroup,long_ratio:long,short_ratio:short,long_short_ratio:ratio,interval,captured_at:iso(latest.timestamp)}));
}
export default {async fetch(request,env){
 const url=new URL(request.url);
 if(url.pathname==="/health")return json({ok:true,service:"sol-test-market-gateway",provider:"Binance USD-M Futures",version:"2.0.1"});
 if(request.method!=="GET")return json({error:"method_not_allowed"},405);
 if(!env.GATEWAY_ACCESS_TOKEN||request.headers.get("authorization")!=="Bearer "+env.GATEWAY_ACCESS_TOKEN)return json({error:"unauthorized"},401);
 if(url.pathname!=="/v1/sol/perpetual/snapshot"&&url.pathname!=="/v1/sol/market")return json({error:"not_found",supported:["/health","/v1/sol/perpetual/snapshot"]},404);
 const symbol=(url.searchParams.get("symbol")||"SOLUSDT").toUpperCase();
 if(symbol!=="SOLUSDT")return json({error:"unsupported_symbol"},400);
 const requested=(url.searchParams.get("timeframes")||TIMEFRAMES.join(",")).split(",").map(x=>x.trim()).filter(Boolean);
 if(!requested.length||requested.some(x=>!TIMEFRAMES.includes(x)))return json({error:"invalid_timeframes",allowed:TIMEFRAMES},400);
 try{
  const tasks=[
   get("/fapi/v1/ticker/24hr?symbol="+symbol),
   get("/fapi/v1/premiumIndex?symbol="+symbol),
   get("/fapi/v1/openInterest?symbol="+symbol),
   get("/fapi/v1/depth?symbol="+symbol+"&limit=20"),
   get("/futures/data/openInterestHist?symbol="+symbol+"&period=5m&limit=100").catch(()=>[]),
   get("/futures/data/globalLongShortAccountRatio?symbol="+symbol+"&period=5m&limit=100").catch(()=>[]),
   get("/futures/data/topLongShortPositionRatio?symbol="+symbol+"&period=5m&limit=100").catch(()=>[]),
   ...requested.map(tf=>get("/fapi/v1/klines?symbol="+symbol+"&interval="+tf+"&limit=100"))
  ];
  const values=await Promise.all(tasks);
  const [ticker,premium,oi,depth,oiHistory,globalRatio,topPositionRatio,...klineSets]=values;
  const asOfMs=Date.now(),asOf=new Date(asOfMs).toISOString();
  const market={price:Number(ticker.lastPrice),price_change_24h_pct:Number(ticker.priceChangePercent),quote_volume_24h:Number(ticker.quoteVolume),open_interest_contracts:Number(oi.openInterest),open_interest_usd:Number(oi.openInterest)*Number(premium.markPrice),funding_rate:Number(premium.lastFundingRate),mark_price:Number(premium.markPrice),index_price:Number(premium.indexPrice),next_funding_time:premium.nextFundingTime};
  const candles={};
  for(let i=0;i<requested.length;i++){candles[requested[i]]=klineSets[i].map(mapKline).filter(k=>Date.parse(k.close_time)<=asOfMs);if(!candles[requested[i]].length)throw new Error("No closed candles returned for "+requested[i]);}
  const oiPoints=Array.isArray(oiHistory)?oiHistory.filter(x=>Number(x.timestamp)<=asOfMs).map(x=>({timestamp:Number(x.timestamp),oi_contracts:Number(x.sumOpenInterest),oi_usd:Number(x.sumOpenInterestValue)})).sort((a,b)=>a.timestamp-b.timestamp):[];
  const openInterest=[];
  for(const [interval,minutes] of Object.entries(WINDOWS)){
   const target=asOfMs-minutes*5*60*1000,baseline=[...oiPoints].reverse().find(x=>x.timestamp<=target),currentUsd=market.open_interest_usd;
   openInterest.push({source:"binance",exchange:"binance",symbol,interval,captured_at:asOf,oi_contracts:market.open_interest_contracts,oi_usd:currentUsd,oi_change:baseline?currentUsd-baseline.oi_usd:null,oi_change_pct:baseline&&baseline.oi_usd?((currentUsd/baseline.oi_usd)-1)*100:null,metadata:{baseline_timestamp:baseline?iso(baseline.timestamp):null,history_points:oiPoints.length}});
  }
  const fiveMinute=candles["5m"]||[],takerFlow=[];
  for(const [interval,count] of Object.entries(WINDOWS)){
   const sample=fiveMinute.slice(-count);if(sample.length<count)continue;
   const buy=sample.reduce((sum,x)=>sum+x.taker_buy_base_volume,0),total=sample.reduce((sum,x)=>sum+x.volume,0),sell=Math.max(0,total-buy);
   takerFlow.push({source:"binance",exchange:"binance",symbol,interval,captured_at:asOf,taker_buy_volume:buy,taker_sell_volume:sell,volume_delta:buy-sell,cvd_value:buy-sell,metadata:{method:"5m_kline_taker_buy_base_volume",bars:sample.length}});
  }
  const marketStructure=[...ratioRows(globalRatio,asOfMs,"account_ratio","all_accounts"),...ratioRows(topPositionRatio,asOfMs,"position_ratio","top_trader")];
  return json({ok:true,source:"Binance USD-M Futures public REST API",symbol,as_of:asOf,market,orderbook:{bids:depth.bids.map(x=>[Number(x[0]),Number(x[1])]),asks:depth.asks.map(x=>[Number(x[0]),Number(x[1])]),last_update_id:depth.lastUpdateId},candles,open_interest:openInterest,taker_flow:takerFlow,market_structure:marketStructure,funding:[{source:"binance",exchange:"binance",symbol,funding_rate:market.funding_rate,next_funding_time:iso(premium.nextFundingTime),captured_at:asOf,metadata:{mark_price:market.mark_price,index_price:market.index_price}}],liquidations:[],source_status:{binance:{status:"ok",updated_at:asOf,optional_history:{open_interest:oiPoints.length>0,global_long_short_ratio:Array.isArray(globalRatio)&&globalRatio.length>0,top_position_ratio:Array.isArray(topPositionRatio)&&topPositionRatio.length>0}}}});
 }catch(error){return json({ok:false,error:"upstream_error",message:String(error.message||error),source_status:{binance:"failed"}},502);}
}};
