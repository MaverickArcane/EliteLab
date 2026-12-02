/* Server reachability is independent of how recently the game wrote a journal. */
export class ConnectionStatus {
  constructor({render, now = () => Date.now(), timeout = 45000}) {
    this.render = render; this.now = now; this.timeout = timeout;
    this.last = null; this.connected = false;
  }
  seen() { this.last = this.now(); this.connected = true; this.check(); }
  lost() { this.connected = false; this.check(); }
  check() {
    const live = this.connected && this.last !== null && this.now() - this.last < this.timeout;
    this.render(live, live ? 'connected' : 'disconnected - displayed data may be stale');
    return live;
  }
}
