/** A typed request has a client id. Only its server tool receipt can identify the
 * researcher. The result list and the receipt may arrive in either order. */
import type {ResearchSession, ToolRun} from './protocol';
import {researchersMade} from './chat-cards';

export interface DraftStart {
  session:string;
  request:string;
  receipt?:{researchers:string[]; requests:string[]};
}
export interface AskSettled {
  requestId:string;
  ok:boolean;
  error:string|null;
  runs:ToolRun[];
}

export function beginStart(session:string,request:string):DraftStart {
  return {session,request};
}

export function settleStart(start:DraftStart|null,detail:AskSettled|null|undefined):
  {kind:'ignored'}|{kind:'failed'|'declined'|'unconfirmed';words:string}|{kind:'accepted';start:DraftStart} {
  if(!start || !detail || detail.requestId!==start.request)return {kind:'ignored'};
  const runs=detail.runs.filter(run=>run.tool==='start_researcher');
  const successes=runs.filter(run=>run.ok);
  const researchers=successes.flatMap(researchersMade);
  const requests=successes.flatMap(run=>run.requestId?[run.requestId]:[]);
  if(researchers.length||requests.length)return {kind:'accepted',start:{...start,receipt:{researchers,requests}}};
  const refusal=runs.find(run=>run.ok===false)?.summary;
  if(!successes.length&&refusal)return {kind:'declined',words:refusal};
  if(!detail.ok)return {kind:'failed',words:detail.error||'The Assistant could not confirm this request.'};
  return {kind:'unconfirmed',words:'Check the Assistant’s reply before starting again. It may need more information.'};
}

export function adoptedResearcher(start:DraftStart|null,rows:readonly ResearchSession[],session:string):ResearchSession|null {
  if(!start?.receipt || start.session!==session)return null;
  const {researchers,requests}=start.receipt;
  return rows.find(row=>(row.sitting||row.day)===session && (researchers.length
    ? researchers.includes(row.rid) : !!row.requestId && requests.includes(row.requestId)))??null;
}

export function draftLine(start:DraftStart|null):string {
  return !start?'Draft':start.receipt?'Waiting for researcher':'Sending…';
}

export const unconfirmed='Check Researchers before trying again. The request may still be running.';
export const ADOPT_WAIT_MS=90_000;
