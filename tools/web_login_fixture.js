'use strict';
// Execute the actual rendered login script using the real parsed form
// markup, in an owned DOM/transport/timer fixture. No browser installation,
// network, historical source or external Node package is needed.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const spec = JSON.parse(fs.readFileSync(0, 'utf8'));

class Element {
    constructor(node, parent = null) {
        this.tag = node.tag;
        this.attrs = node.attrs;
        this.parentElement = parent;
        this.id = this.attrs.id || '';
        this.type = this.attrs.type || '';
        this.dataset = Object.fromEntries(Object.entries(this.attrs)
            .filter(([key]) => key.startsWith('data-'))
            .map(([key, value]) => [key.slice(5), value]));
        this.className = this.attrs.class || '';
        this.disabled = 'disabled' in this.attrs;
        this.listeners = {};
        this.children = node.children.map(child => new Element(child, this));
        this._text = node.text;
        this.classList = {
            contains: value => this.className.split(/\s+/).includes(value),
            toggle: (value, force) => {
                const classes = new Set(this.className.split(/\s+/).filter(Boolean));
                if (force === undefined) force = !classes.has(value);
                if (force) classes.add(value); else classes.delete(value);
                this.className = [...classes].join(' ');
                return force;
            }
        };
    }
    get textContent() { return this._text + this.children.map(child => child.textContent).join(''); }
    set textContent(text) { this._text = String(text); this.children = []; }
    set innerHTML(_) { throw new Error('UI must render messages as text, not markup'); }
    matches(selector) {
        if (selector.startsWith('#')) return this.id === selector.slice(1);
        if (selector.startsWith('[')) return selector.slice(1, -1) in this.attrs;
        const [tag, cls] = selector.split('.');
        return (!tag || this.tag === tag) && (!cls || this.classList.contains(cls));
    }
    querySelectorAll(selector) {
        return this.children.flatMap(child => [
            ...(child.matches(selector) ? [child] : []), ...child.querySelectorAll(selector)
        ]);
    }
    querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
    addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
    async fire(name, event = {}) {
        assert.ok(this.listeners[name]?.length, 'missing event handler: ' + name);
        for (const fn of this.listeners[name]) await fn.call(this, event);
    }
}
async function main() {
    const root = new Element(spec.dom);
    const document = {
        querySelectorAll: selector => root.querySelectorAll(selector),
        getElementById: id => root.querySelector('#' + id)
    };
    const timers = [], calls = [];
    let outcome;
    class FormData {
        constructor(form) {
            this.form = form;
            this.fields = Object.fromEntries(form.querySelectorAll('input')
                .filter(input => input.attrs.name && !input.disabled)
                .map(input => [input.attrs.name, input.attrs.value || '']));
        }
    }
    const url = 'https://fixture.invalid/login';
    async function fetch(target, options) {
        calls.push({target, options});
        if (outcome === 'network_failure') throw new Error('owned network failure');
        return {json: async () => {
            if (outcome === 'invalid_json') throw new Error('owned decode failure');
            return outcome;
        }};
    }
    vm.runInNewContext(spec.script, {document, FormData, fetch,
        window: {location: {href: url}}, setTimeout: fn => timers.push(fn)},
        {filename: 'rendered-index.js', timeout: 1000});

    const forms = document.querySelectorAll('form.ajax-form');
    const tabs = document.querySelectorAll('.tab');
    const box = document.getElementById('message');
    const title = document.getElementById('formTitle');
    const desc = document.getElementById('formDesc');
    const copy = spec.copy;
    const titleKeys = {login: 'login_title', register: 'register_submit', forgot: 'forgot_submit'};
    const cases = [];
    const active = target => {
        assert.deepEqual(forms.filter(f => f.classList.contains('active')).map(f => f.id), [target]);
        assert.deepEqual(tabs.filter(t => t.classList.contains('active')).map(t => t.dataset.target), [target]);
        assert.equal(title.textContent, copy[titleKeys[target]]);
        assert.equal(desc.textContent, copy[target + '_description']);
        assert.equal(box.className, 'message');
        assert.equal(box.textContent, '');
    };
    assert.deepEqual(forms.map(f => f.id).sort(), ['forgot', 'login', 'register']);
    assert.deepEqual(tabs.map(t => t.dataset.target).sort(), ['forgot', 'login', 'register']);
    for (const tab of tabs) {
        box.className = 'message show info'; box.textContent = 'previous result';
        await tab.fire('click'); active(tab.dataset.target);
    }
    const links = document.querySelectorAll('[data-switch]');
    assert.deepEqual(links.map(link => link.dataset.switch).sort(), ['forgot', 'login']);
    for (const link of links) {
        box.className = 'message show error'; box.textContent = 'previous result';
        await link.fire('click'); active(link.dataset.switch);
    }
    cases.push('tab_and_link_switch_clear_previous_feedback');

    const toggles = document.querySelectorAll('.toggle-password');
    assert.equal(toggles.length, 2);
    for (const button of toggles) {
        const input = button.parentElement.querySelector('input');
        assert.ok(input);
        assert.equal(input.type, 'password');
        assert.equal(button.textContent.trim(), copy.password_show);
        await button.fire('click');
        assert.equal(input.type, 'text'); assert.equal(button.textContent, copy.password_hide);
        await button.fire('click');
        assert.equal(input.type, 'password'); assert.equal(button.textContent, copy.password_show);
    }
    cases.push('password_visibility_round_trip');

    async function submit(form, reply, type, message, delayed) {
        outcome = reply;
        const button = form.querySelector('.submit'), original = button.textContent;
        const before = calls.length;
        let prevented = false;
        const running = form.fire('submit', {preventDefault: () => { prevented = true; }});
        assert.ok(prevented);
        assert.equal(button.disabled, true); assert.equal(button.textContent, copy.processing);
        await running;
        assert.equal(calls.length, before + 1);
        const {target, options} = calls.at(-1);
        assert.equal(target, url); assert.equal(options.method, 'POST');
        assert.equal(options.headers['X-Requested-With'], 'XMLHttpRequest');
        assert.equal(options.body.form, form);
        assert.equal(options.body.fields.action, form.id);
        assert.equal(options.body.fields.csrf_token, 'stable_fixture');
        if (delayed) {
            assert.equal(timers.length, 1);
            assert.equal(button.disabled, true);
            timers.shift()();
        } else assert.equal(timers.length, 0);
        assert.equal(box.className, 'message show ' + type);
        assert.equal(box.textContent, message);
        assert.equal(button.disabled, false);
        assert.equal(button.textContent, original);
    }
    for (const form of forms) {
        const reply = spec.responses[form.id];
        await submit(form, reply, reply.status, reply.message, true);
    }
    cases.push('all_forms_ajax_csrf_response_and_restore');
    const form = forms.find(f => f.id === 'login');
    const literal = 'Fixture <fixture-copy> & " \'';
    await submit(form, {status: 'info', message: literal}, 'info', literal, true);
    await submit(form, {}, 'info', copy.processed, true);
    cases.push('response_and_fallback_render_literal_text');
    for (const error of ['network_failure', 'invalid_json']) {
        await submit(form, error, 'error', copy.unavailable, false);
        const reply = spec.responses.login;
        await submit(form, reply, reply.status, reply.message, true);
    }
    cases.push('transport_and_decode_failure_restore_submission');
    console.log(JSON.stringify(cases));
}
main().catch(error => { console.error(error); process.exitCode = 1; });
