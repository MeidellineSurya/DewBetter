// Connecting Google Calendar: open Google's consent page in the system's sign-in browser, then
// hand its answer to the API (DECISION_LOG.md D-051). The app never sees a Google password or
// token: the browser is the system's, and the API swaps the one-time code for tokens itself.

import * as Linking from 'expo-linking';
import * as WebBrowser from 'expo-web-browser';
import { useState } from 'react';

import * as api from '../api/endpoints';
import { phoneTimeZone } from '../lib/times';
import { writeCache } from '../storage/cache';

export function useGoogleConnect() {
  const [connecting, setConnecting] = useState(false);
  const [message, setMessage] = useState('');

  async function connect() {
    setMessage('');
    setConnecting(true);
    try {
      // In Expo Go an exp:// address; in a built app, dewbetter://google-calendar.
      const returnUrl = Linking.createURL('google-calendar');
      const { authorization_url } = await api.startGoogle(returnUrl);
      const result = await WebBrowser.openAuthSessionAsync(authorization_url, returnUrl);
      if (result.type !== 'success') return; // they closed the browser: nothing happened

      const answer = Linking.parse(result.url).queryParams ?? {};
      if (answer.error === 'denied') {
        setMessage('You didn’t allow access, so nothing was connected.');
      } else if (typeof answer.state !== 'string' || typeof answer.code !== 'string') {
        setMessage('Google couldn’t finish signing in. Try again.');
      } else {
        const calendar = await api.completeGoogle({
          state: answer.state,
          code: answer.code,
          time_zone: phoneTimeZone(),
        });
        await writeCache('calendar', calendar);
      }
    } catch (caught) {
      setMessage(caught instanceof Error ? caught.message : 'Something went wrong.');
    } finally {
      setConnecting(false);
    }
  }

  return { connect, connecting, message };
}
