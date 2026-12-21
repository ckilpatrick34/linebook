import {collegeIdentity} from './api/slate.mjs'

// Exact-start requests can see a newer schedule than the model snapshot.
export function matchesForecast(row, game){
 const key=collegeIdentity(row.k,game)
 if(key===undefined)return true // Other leagues use the caller's event checks.
 return typeof game.neutral==='boolean' && key!==null &&
  key===game.forecastKey && key===row.m?.forecastKey
}
