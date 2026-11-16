(() => {
  'use strict';

  const script = document.currentScript;
  const business = script.dataset.business;
  const property = business === 'maple-street-pm';
  const title = property ? 'Maple Street assistant' : 'Harbor Point assistant';
  const greeting = script.dataset.greeting || (property
    ? "Hi, I'm the Maple Street assistant. Ask me about our available homes."
    : "Hi, I'm the Harbor Point assistant. Ask me anything about your immigration case.");
  const webhook = new URLSearchParams(location.search).get('webhook')
    || script.dataset.webhook;
  const key = `lead-chat:${business}`;
  const bookingResponseLost = "We couldn't confirm that time. Please contact the firm before trying again.";
  const uuid = () => globalThis.crypto?.randomUUID?.()
    || `${Date.now()}-${Math.random().toString(16).slice(2)}`;

  function fresh() {
    return {
      session: `chat-${uuid()}`,
      email: '',
      messages: [{reply: greeting}],
    };
  }

  let state;
  try {
    state = JSON.parse(localStorage.getItem(key));
  } catch (_) {
    // Private browsing can deny storage; the chat still works without it.
  }
  if (!state || !Array.isArray(state.messages) || !state.session) {
    state = fresh();
  }

  function save() {
    try {
      localStorage.setItem(key, JSON.stringify(state));
    } catch (_) {
      // Storage is optional, including when a transcript exceeds its quota.
    }
  }

  const css = document.createElement('link');
  css.rel = 'stylesheet';
  css.href = new URL('chat.css', script.src).href;
  document.head.append(css);

  const root = document.createElement('section');
  root.className = 'lr-chat';
  root.style.setProperty('--accent', script.dataset.accent
    || (property ? '#2f6b4f' : '#1f3a5f'));
  root.innerHTML = `
    <button type="button" class="launcher" aria-expanded="false">Chat with us</button>
    <section class="panel" role="dialog" aria-label="${title}" hidden>
      <header>
        <strong>${title}</strong>
        <button type="button" class="close" aria-label="Close chat">×</button>
      </header>
      <div class="messages" role="log" aria-live="polite" aria-relevant="additions"></div>
      <form class="composer">
        <input name="message" aria-label="Your message" placeholder="Ask a question…"
               maxlength="1000" required autocomplete="off">
        <input name="website" tabindex="-1" autocomplete="off" aria-hidden="true" hidden>
        <button type="submit">Send</button>
      </form>
      <footer><button type="button" class="reset">Start over</button></footer>
    </section>`;
  document.body.append(root);

  const $ = selector => root.querySelector(selector);
  const panel = $('.panel');
  const launcher = $('.launcher');
  const messages = $('.messages');
  const composer = $('.composer');
  let waiting = false;
  let scrollFrame;

  function scrollToNewest() {
    // Rendering can happen while hidden or before CSS loads. Wait for layout,
    // and repeat when the panel is opened or resized, rather than guessing heights.
    cancelAnimationFrame(scrollFrame);
    scrollFrame = requestAnimationFrame(() => {
      messages.scrollTop = messages.scrollHeight;
    });
  }

  css.addEventListener('load', scrollToNewest);
  window.addEventListener('resize', scrollToNewest);
  new ResizeObserver(scrollToNewest).observe(messages);

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text) {
      element.textContent = text;
    }
    if (className) {
      element.className = className;
    }
    return element;
  }

  function button(text, onClick, className) {
    const element = node('button', text, className);
    element.type = 'button';
    element.addEventListener('click', onClick);
    return element;
  }

  function field(form, label, name, type, required, value = '') {
    const wrapper = node('label', label);
    const input = node('input');
    input.name = name;
    input.type = type;
    input.required = required;
    input.value = value;
    if (name === 'name') {
      input.maxLength = 120;
    }
    wrapper.append(input);
    form.append(wrapper);
    return input;
  }

  function append(record) {
    state.messages.push(record);
    save();
    render();
  }

  function renderEmailCard(message) {
    if (message.emailDone) {
      const email = message.savedEmail || state.email;
      const text = message.emailDone === 'saved'
        ? `Thanks, we'll use ${email} if we get cut off.`
        : 'No problem. You can keep chatting without leaving an email.';
      // User-entered email is always text, never interpolated into HTML.
      messages.append(node('p', text, 'quiet email-note'));
      return;
    }

    const card = node('form', '', 'card email-card');
    card.append(node('p', 'Leave your email in case we get cut off'));
    field(card, 'Email', 'email', 'email', true, state.email);
    const submit = node('button', 'Save');
    submit.type = 'submit';
    card.append(submit);
    card.append(button('No thanks', () => {
      message.emailDone = 'skipped';
      save();
      render();
    }, 'secondary'));
    card.addEventListener('submit', async event => {
      event.preventDefault();
      const email = card.elements.email.value;
      if (await send({kind: 'contact', email})) {
        state.email = email;
        message.savedEmail = email;
        message.emailDone = 'saved';
        save();
        render();
      }
    });
    messages.append(card);
  }

  function renderSlots(message) {
    const slots = node('div', '', 'slots');
    message.ui.slots.forEach(slot => {
      const selected = message.selected?.index === slot.index;
      const choice = button(`${selected ? '✓ ' : ''}${slot.label}`, () => {
        message.selected = slot;
        save();
        render();
        messages.querySelector('.booking-form input')?.focus();
        scrollToNewest();
      }, selected ? 'selected' : '');
      // Keep the offer in the transcript after selection, replacement or booking.
      // The waiting-state update must not accidentally unlock historical buttons.
      choice.dataset.locked = String(!!message.selected || !!message.superseded);
      choice.setAttribute('aria-pressed', String(selected));
      slots.append(choice);
    });
    messages.append(slots);

    if (message.selected) {
      const label = message.selected.label.replace(/ \([^)]*\)$/, '');
      messages.append(node('div', label, 'bubble visitor slot-choice'));
      if (!message.superseded) {
        renderBookingForm(message);
      }
    }
  }

  function renderBookingForm(message) {
    const form = node('form', '', 'card booking-form');
    form.append(node('p', `Book: ${message.selected.label}`));
    field(form, 'Your name', 'name', 'text', true);
    field(form, 'Email', 'email', 'email', true, state.email);
    field(form, 'Phone (optional)', 'phone', 'tel', false);
    const submit = node('button', property ? 'Book showing' : 'Book consult');
    submit.type = 'submit';
    form.append(submit);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(form));
      state.email = data.email;
      await send({...data, kind: 'book', slot_index: message.selected.index});
    });
    messages.append(form);
  }

  function renderBookedCard(booked) {
    const card = node('div', '', 'card booked-card');
    card.append(node('strong', "You're booked"), node('p', booked.label));
    const link = booked.meet_link;
    if (link && /^https:\/\/meet\.google\.com\//.test(link)) {
      const anchor = node('a', 'Join Google Meet', 'meet');
      anchor.href = link;
      anchor.target = '_blank';
      anchor.rel = 'noopener noreferrer';
      card.append(anchor);
    }
    card.append(node('p', 'This is your confirmation.'));
    messages.append(card);
  }

  function render() {
    messages.replaceChildren();
    state.messages.forEach(message => {
      if (message.reply) {
        messages.append(node('div', message.reply,
          `bubble ${message.visitor ? 'visitor' : ''}`));
      }
      if (message.ui?.ask_email) {
        renderEmailCard(message);
      }
      if (message.ui?.slots) {
        renderSlots(message);
      }
      if (message.ui?.booked) {
        renderBookedCard(message.ui.booked);
      }
    });
    if (waiting) {
      messages.append(node('div', 'Typing…', 'bubble typing'));
    }
    root.querySelectorAll('button:not(.close), input').forEach(element => {
      element.disabled = waiting || element.dataset.locked === 'true';
    });
    scrollToNewest();
  }

  function closeSlotOffers() {
    state.messages.forEach(message => {
      if (message.ui?.slots) {
        message.superseded = true;
      }
    });
  }

  async function send(payload) {
    if (waiting) {
      return false;
    }
    if (payload.kind === 'message') {
      append({reply: payload.message, visitor: true});
    }
    waiting = true;
    render();
    try {
      const response = await fetch(webhook, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          ...payload,
          business_id: business,
          session_id: state.session,
          message_id: uuid(),
          honeypot: composer.elements.website.value,
        }),
      });
      const body = await response.json();
      if (!response.ok || !body.ok) {
        throw new Error('request failed');
      }
      if (body.ui?.slots || body.ui?.booked || body.ui?.booking_failed) {
        closeSlotOffers();
      }
      if (body.reply || body.ui) {
        append({reply: body.ui?.booked ? null : body.reply, ui: body.ui});
      }
      return true;
    } catch (_) {
      if (payload.kind === 'book') {
        // A missing response does not prove Google failed to create the event.
        // Never invite the visitor to submit the booking a second time.
        closeSlotOffers();
        append({reply: bookingResponseLost, ui: {booking_failed: true}});
      } else {
        append({reply: "Couldn't send just now. Please try again in a minute."});
      }
      return false;
    } finally {
      waiting = false;
      render();
    }
  }

  launcher.addEventListener('click', () => {
    panel.hidden = false;
    launcher.hidden = true;
    launcher.setAttribute('aria-expanded', 'true');
    composer.elements.message.focus();
    scrollToNewest();
  });

  $('.close').addEventListener('click', () => {
    panel.hidden = true;
    launcher.hidden = false;
    launcher.setAttribute('aria-expanded', 'false');
    launcher.focus();
  });

  $('.reset').addEventListener('click', () => {
    if (waiting) {
      return;
    }
    state = fresh();
    save();
    render();
    composer.elements.message.focus();
  });

  composer.addEventListener('submit', async event => {
    event.preventDefault();
    const text = composer.elements.message.value.trim();
    if (!text || waiting) {
      return;
    }
    composer.elements.message.value = '';
    await send({kind: 'message', message: text});
    composer.elements.message.focus();
  });

  panel.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      $('.close').click();
    }
  });

  render();
})();
