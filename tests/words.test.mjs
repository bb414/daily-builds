// What goes in a code, and what a phone does with it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { Q } from './load.mjs';

const ids = list => list.map(n => n.id);
const make = (kind, f) => Q.buildPayload(kind, f);

test('links are tidied, and the reader is told', () => {
  assert.equal(make('link', { url: ' example.org/join ' }).text, 'https://example.org/join');
  assert.equal(make('link', { url: '<https://example.org/a>' }).text, 'https://example.org/a');
  const t = make('link', { url: 'https://example.org/a?x=1&utm_source=poster&fbclid=9#top' });
  assert.equal(t.text, 'https://example.org/a?x=1#top');
  assert.deepEqual(ids(t.notes), ['trackers-off']);
  assert.equal(make('link', { url: 'https://example.org/?utm_source=a', clean: false }).text, 'https://example.org/?utm_source=a');
  assert.equal(make('link', { url: 'https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fexample.org%2Fa&data=1' }).text, 'https://example.org/a');
  assert.equal(make('link', { url: 'https://example.org/a\n  b' }).text, 'https://example.org/ab');
});

test('links that would not work for other people are stopped', () => {
  const stop = url => ids(make('link', { url }).problems);
  assert.deepEqual(stop('https://docs.google.com/forms/d/abc/edit'), ['edit-link']);
  assert.deepEqual(stop('https://docs.google.com/forms/d/e/abc/viewform'), []);
  assert.deepEqual(stop('http://192.168.1.4/menu'), ['private']);
  assert.deepEqual(stop('http://localhost:3000'), ['private']);
  assert.deepEqual(stop('just some words'), ['not-link']);
  assert.deepEqual(stop(''), ['empty']);
  assert.ok(ids(make('link', { url: 'https://bit.ly/abc' }).notes).includes('middleman'));
  assert.ok(ids(make('link', { url: 'http://example.org' }).notes).includes('http'));
});

test('a bracket that belongs to the link is kept', () => {
  assert.equal(make('link', { url: 'https://example.org/wiki/Bath_(city)' }).text, 'https://example.org/wiki/Bath_(city)');
  assert.equal(make('link', { url: '(https://example.org/a)' }).text, 'https://example.org/a');
});

test('the number that will be dialled is always shown', () => {
  assert.match(make('phone', { number: '447700900482' }).notes[0].say, /\+447700900482\./);
  assert.deepEqual(ids(make('phone', { number: '(555) 123-4567' }).notes), ['country']);
});

test('a broken wrapped link does not crash the check', () => {
  assert.equal(make('link', { url: 'https://www.google.com/url?q=https://' }).text, 'https://www.google.com/url?q=https://');
});

test('Wi-Fi names and passwords with awkward characters come back whole', () => {
  for (const password of ['plain-old-1', 'semi;colon:1', 'back\\slash"9', 'a,b;c:d\\e"f']) {
    const p = make('wifi', { ssid: 'Pool; side', password });
    const back = Q.explain(p.text);
    assert.equal(back.fields.password, password);
    assert.equal(back.fields.ssid, 'Pool; side');
  }
  assert.equal(make('wifi', { ssid: 'Open', security: 'nopass' }).text, 'WIFI:T:nopass;S:Open;;');
  assert.deepEqual(ids(make('wifi', { ssid: 'X', password: 'short' }).problems), ['short-pass']);
  assert.deepEqual(ids(make('wifi', { ssid: 'X' }).problems), ['no-pass']);
});

test('contacts, events, messages, emails and calls', () => {
  const c = Q.explain(make('contact', { name: 'Nerys Haddow', org: 'Lido, Ltd; pools', phone: '07700 900482', email: 'n@example.org' }).text);
  assert.deepEqual(c.lines.slice(0, 3), [['Name', 'Nerys Haddow'], ['Organisation', 'Lido, Ltd'], ['Phone', '+447700900482']].map((l, i) => (i === 1 ? ['Organisation', 'Lido, Ltd; pools'] : l)));
  const e = make('event', { title: 'Gala', date: '2027-06-12', start: '22:00', end: '01:30', place: 'Pool' });
  assert.match(e.text, /DTEND:20270613T013000/);
  assert.deepEqual(ids(e.notes), ['overnight']);
  assert.match(make('event', { title: 'Fair', date: '2027-12-31' }).text, /DTSTART;VALUE=DATE:20271231\nDTEND;VALUE=DATE:20280101/);
  assert.deepEqual(ids(make('event', { title: 'X', date: '2027-02-31' }).problems), ['date']);
  assert.equal(make('message', { number: '07700 900482', body: 'Is it open?' }).text, 'https://wa.me/447700900482?text=Is%20it%20open%3F');
  assert.equal(make('message', { app: 'sms', number: '+420 601 123 456', body: 'Hi' }).text, 'SMSTO:+420601123456:Hi');
  assert.equal(make('email', { to: 'a@example.org', subject: 'Lane & time' }).text, 'mailto:a@example.org?subject=Lane%20%26%20time');
  assert.equal(make('phone', { number: '(020) 7946 0123' }).text, 'tel:+442079460123');
});

test('euro transfers follow the European format and check the IBAN', () => {
  const p = make('pay', { scheme: 'sepa', name: 'Wexcombe Lido', account: 'DE89 3704 0044 0532 0130 00', amount: '1.250,5', reference: 'Swim' });
  assert.equal(p.text, 'BCD\n002\n1\nSCT\n\nWexcombe Lido\nDE89370400440532013000\nEUR1250.50\n\n\nSwim');
  assert.equal(Q.codeFor(p, { level: 'H' }).level, 'M');
  assert.deepEqual(ids(make('pay', { scheme: 'sepa', name: 'X', account: 'DE88370400440532013000' }).problems), ['iban']);
});

test('Czech payments accept a home account number', () => {
  const p = make('pay', { scheme: 'cz', account: '19-2000145399/0800', amount: '450', reference: 'Členství * 2027', symbol: '42' });
  assert.equal(p.text, 'SPD*1.0*ACC:CZ6508000000192000145399*AM:450.00*CC:CZK*MSG:CLENSTVI %2A 2027*X-VS:42*');
  assert.deepEqual(ids(make('pay', { scheme: 'cz', account: '19-2000145398/0800' }).problems), ['iban']);
});

test('PayNow codes carry the right checksum', () => {
  // Two published strings whose last four characters are known.
  assert.equal(Q.crc16('00020101021226470009SG.PAYNOW010120208123456780301004082026030452040000530370254040.995802SG5911testcompany6009Singapore62270123testordernumber123456786304'), '0047');
  assert.equal(Q.crc16('123456789'), '29B1');
  const p = make('pay', { scheme: 'paynow', account: '9123 4567', name: 'Sweet Corner', amount: '3' });
  assert.match(p.text, /0101002\d\d\+65912345670301/);
  assert.equal(Q.explain(p.text).lines.find(l => l[0] === 'Amount')[1], 'S$3.00');
  assert.deepEqual(ids(make('pay', { scheme: 'paynow', account: 'HELLO' }).problems), ['uen']);
  assert.deepEqual(ids(Q.explain(p.text.slice(0, -1) + (p.text.endsWith('0') ? '1' : '0')).notes), ['crc']);
});

test('amounts are read the way they were meant', () => {
  const of = s => Q.amountOf(s).text;
  assert.equal(of('£1,234.50'), '1234.50');
  assert.equal(of('1.234,50'), '1234.50');
  assert.equal(of('12,5'), '12.50');
  assert.equal(of('3,000'), '3000.00');
  assert.equal(of('100,-'), '100.00');
  for (const s of ['0', '-5', '0.125', 'lots']) assert.ok(Q.amountOf(s).bad, s);
  assert.ok(Q.amountOf('').blank);
});

test('other people’s codes are explained in plain words', () => {
  const does = t => Q.explain(t).does;
  assert.equal(does('https://www.example.org/a'), 'Opens example.org in the browser.');
  assert.match(does('example.org/menu'), /as text/);
  assert.match(does('MECARD:N:Haddow,Nerys;TEL:07700900482;;'), /save a contact/);
  assert.match(does('geo:50.8,-0.1'), /map/);
  assert.match(does('Locker 14'), /Shows “Locker 14”/);
  assert.match(does('SMSTO:+447700900482:Hi: there'), /text message/);
  assert.equal(Q.explain('BEGIN:VEVENT\nSUMMARY:A\nDTSTART:20270101T100000Z\nEND:VEVENT').lines[1][1], '1 January 2027 at 10:00 UTC');
});
