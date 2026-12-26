(() => {
  const completion = document.querySelector('[data-digimail-complete]');
  if (completion) {
    if ('BroadcastChannel' in window) {
      const channel = new BroadcastChannel('digimail-' + completion.dataset.digimailComplete);
      channel.postMessage('finished');
      channel.close();
    }
    if (completion.dataset.success === 'true') window.close();
    return;
  }

  const form = document.querySelector('[data-digimail-popup]');
  const dialog = document.querySelector('[data-digimail-dialog]');
  if (!form || !dialog?.showModal || !window.crypto?.getRandomValues) return;
  const status = dialog.querySelector('[data-digimail-status]');
  const sameTab = dialog.querySelector('[data-digimail-same-tab]');
  let flow;
  let continueHere = false;

  function stop() {
    if (!flow) return;
    clearInterval(flow.timer);
    flow.channel?.close();
    flow.parameter.remove();
    try { flow.popup.close(); } catch {}
    form.removeAttribute('target');
    flow = null;
  }

  dialog.addEventListener('close', stop);
  dialog.querySelector('[data-digimail-cancel]').addEventListener('click', () => dialog.close());
  sameTab.addEventListener('click', () => {
    if (!flow) return;
    const { submitter, destination } = flow;
    stop();
    dialog.close();
    if (destination) {
      location.assign(destination);
    } else {
      continueHere = true;
      form.requestSubmit(submitter);
    }
  });

  async function refresh(current) {
    if (flow !== current || current.polling) return;
    current.polling = true;
    try {
      const response = await fetch(current.statusURL, { cache: 'no-store', credentials: 'same-origin' });
      if (!response.ok || flow !== current) return;
      const result = await response.json();
      if (flow !== current) return;
      if (result.status === 'pending') {
        if (Date.now() > current.deadline) {
          clearInterval(current.timer);
          status.textContent = 'This sign-in has expired. Continue here to start again.';
        }
        return;
      }
      const destination = new URL(result.destination, location.origin);
      if (destination.origin !== location.origin) return;
      if (result.status === 'success') {
        stop();
        dialog.close();
        location.assign(destination.href);
      } else if (result.status === 'failed') {
        clearInterval(current.timer);
        current.destination = destination.href;
        status.textContent = 'Sign-in did not finish. Return to DigiNorth to see the details.';
        sameTab.textContent = 'Return to DigiNorth';
      }
    } catch {
      // The popup can still finish while the main tab is reconnecting.
    } finally {
      current.polling = false;
    }
  }

  form.addEventListener('submit', event => {
    if (continueHere) {
      continueHere = false;
      return;
    }
    if (flow) {
      event.preventDefault();
      return;
    }
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)),
      byte => byte.toString(16).padStart(2, '0')).join('');
    const name = 'digimail-' + id;
    const popup = window.open('', name, 'popup,width=480,height=640');
    if (!popup) return;
    const parameter = document.createElement('input');
    parameter.type = 'hidden';
    parameter.name = 'popup';
    parameter.value = id;
    form.append(parameter);
    form.target = name;
    const statusURL = new URL(dialog.dataset.statusUrl, location.origin);
    statusURL.searchParams.set('popup', id);
    const channel = 'BroadcastChannel' in window ? new BroadcastChannel(name) : null;
    const current = {popup, parameter, statusURL, channel, submitter: event.submitter,
      deadline: Date.now() + 5 * 60_000};
    flow = current;
    if (channel) channel.onmessage = () => refresh(current);
    current.timer = setInterval(() => refresh(current), 1500);
    status.textContent = 'The DigiMail window will bring you back here when you finish.';
    sameTab.textContent = 'Continue in this tab';
    dialog.showModal();
  });
})();
