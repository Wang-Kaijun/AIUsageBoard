// Run only in the dedicated membership profile. Keep the login token in Chrome.
(async () => {
    if (location.href === 'about:blank') return {state: 'loading'};
    if (location.origin !== 'https://www.kimi.com') return {state: 'unavailable'};
    if (document.readyState === 'loading') return {state: 'loading'};
    try {
        // Kimi renews its short-lived access token asynchronously. During
        // renewal the SPA can move to the home page before storing a new token.
        function pendingSession() {
            const signedOut = document.readyState === 'complete' &&
                /^(登录|登录 Kimi|登录或注册|扫码登录|sign in|log in|sign in to kimi)$/im.test(document.body?.innerText || '');
            return {state: signedOut ? 'login' : 'loading'};
        }
        const token = localStorage.getItem('access_token');
        if (!token) return pendingSession();
        const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
        const {sub, exp} = JSON.parse(atob(payload));
        if (typeof sub !== 'string' || !sub) return {state: 'unavailable'};
        if (Number.isFinite(exp) && exp * 1000 <= Date.now()) return pendingSession();
        if (!/^\/membership\/subscription\/?$/.test(location.pathname)) return {state: 'revisit'};
        const response = await fetch('/apiv2/kimi.gateway.membership.v2.MembershipService/GetSubscriptionStats', {
            method: 'POST',
            credentials: 'same-origin',
            redirect: 'error',
            cache: 'no-store',
            headers: {
                'Authorization': 'Bearer ' + token,
                'Content-Type': 'application/json',
                'Connect-Protocol-Version': '1',
                'x-msh-platform': 'web',
            },
            body: '{}',
        });
        if (response.status === 401 || response.status === 403) {
            // An early rejection can race token rotation. Never keep sending
            // the rejected credential, or copy either token out of Chrome.
            for (let i = 0; i < 20; i++) {
                if (localStorage.getItem('access_token') !== token) return {state: 'loading'};
                await new Promise(resolve => setTimeout(resolve, 200));
            }
            return {state: 'unavailable'};
        }
        if (!response.ok) return {state: 'unavailable'};
        const stats = await response.json();
        const balance = stats.subscriptionBalance ?? stats.subscription_balance;
        if (!balance || (balance.feature && balance.feature !== 'FEATURE_OMNI')
            || (balance.type && balance.type !== 'SUBSCRIPTION')) return {state: 'unavailable'};
        const ratio = balance.amountUsedRatio ?? balance.amount_used_ratio;
        if (ratio == null) return {state: 'unavailable'};
        return {state: 'ready', nodes: {
            account: sub,
            used_ratio: ratio,
            reset_time: balance.expireTime ?? balance.expire_time,
        }};
    } catch {
        return {state: 'unavailable'};
    }
})()
