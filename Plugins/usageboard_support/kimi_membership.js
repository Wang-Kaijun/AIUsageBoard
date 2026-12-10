// Run only in the dedicated membership profile. Keep the login token in Chrome.
(async () => {
    if (location.href === 'about:blank') return {state: 'loading'};
    if (location.origin !== 'https://www.kimi.com' || !/^\/membership\/subscription\/?$/.test(location.pathname)) {
        return {state: 'login'};
    }
    if (document.readyState === 'loading') return {state: 'loading'};
    try {
        const token = localStorage.getItem('access_token');
        if (!token) return {state: 'login'};
        const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
        const {sub} = JSON.parse(atob(payload));
        if (typeof sub !== 'string' || !sub) return {state: 'login'};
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
        if (response.status === 401 || response.status === 403) return {state: 'login'};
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
