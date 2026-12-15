(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.TinyPhosPolling = factory();
})(typeof globalThis === 'object' ? globalThis : this, function () {
  'use strict';

  // A poller runs at most one request at a time. If another refresh is asked
  // for while it is in flight, it drops that response and runs once again.
  function createPoller(fetchValue, applyValue, onError) {
    let pending = null;
    let generation = 0;
    let rerun = false;

    function refresh() {
      generation += 1;
      if (pending) {
        rerun = true;
        return pending;
      }

      pending = (async () => {
        do {
          rerun = false;
          const requestGeneration = generation;
          try {
            const value = await fetchValue();
            if (requestGeneration === generation) applyValue(value);
          } catch (error) {
            if (requestGeneration === generation) onError(error);
          }
        } while (rerun);
      })().finally(() => { pending = null; });
      return pending;
    }

    return refresh;
  }

  return { createPoller };
});
