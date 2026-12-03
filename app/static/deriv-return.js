'use strict';
// Callback page contains no credentials. Drop the single-use code from history
// before a new same-origin navigation, preserving the Strict login cookie.
const target=document.getElementById('derivReturn')?.getAttribute('href');
window.history.replaceState(null,'','/deriv/callback');
window.location.replace(['/settings?deriv=authorized','/settings?deriv=failed'].includes(target)?target:'/settings');
