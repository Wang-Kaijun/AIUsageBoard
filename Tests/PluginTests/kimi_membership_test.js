// Exercise the actual browser expression without a network or Chrome profile.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const script = new vm.Script(fs.readFileSync(
    path.join(__dirname, '../../Plugins/usageboard_support/kimi_membership.js'), 'utf8'));
const page = 'https://www.kimi.com/membership/subscription?tab=quota';
const jwt = exp => 'test.' + Buffer.from(JSON.stringify({sub: 'same', exp})).toString('base64url') + '.test';
const now = Math.floor(Date.now() / 1000);
const fresh = jwt(now + 900);
const expired = jwt(now - 1);

async function probe({url = page, token = fresh, text = '', status = 200, rotate = false} = {}) {
    let reads = 0;
    let requests = 0;
    const result = await script.runInNewContext({
        location: new URL(url),
        document: {readyState: 'complete', body: {innerText: text}},
        atob: value => Buffer.from(value, 'base64').toString(),
        localStorage: {getItem(key) {
            assert.equal(key, 'access_token');
            reads++;
            return token;
        }},
        setTimeout(resolve) {
            if (rotate) token = jwt(now + 1800);
            resolve();
        },
        async fetch(endpoint, options) {
            requests++;
            assert.equal(endpoint, '/apiv2/kimi.gateway.membership.v2.MembershipService/GetSubscriptionStats');
            assert.equal(options.redirect, 'error');
            assert.equal(options.headers.Authorization, 'Bearer ' + fresh);
            return {status, ok: status === 200, json: async () => ({
                subscriptionBalance: {feature: 'FEATURE_OMNI', amountUsedRatio: 0}
            })};
        },
    });
    assert.ok(!JSON.stringify(result).includes('test.'), 'credential escaped the browser');
    return {state: result.state, nodes: result.nodes, reads, requests};
}

(async () => {
    for (const token of [null, expired]) {
        const waiting = await probe({token});
        assert.equal(waiting.state, 'loading');
        assert.equal(waiting.requests, 0);
        assert.equal((await probe({token, text: '登录'})).state, 'login');
    }
    const redirected = await probe({url: 'https://www.kimi.com/'});
    assert.equal(redirected.state, 'revisit');
    assert.equal(redirected.requests, 0);
    const away = await probe({url: 'https://www.kimi.com.example.org/membership/subscription'});
    assert.equal(away.reads, 0);
    assert.equal(away.requests, 0);
    for (const status of [401, 403]) {
        const rotated = await probe({status, rotate: true});
        assert.equal(rotated.state, 'loading');
        assert.equal(rotated.requests, 1);
        const denied = await probe({status});
        assert.equal(denied.state, 'unavailable');
        assert.equal(denied.requests, 1);
    }
    assert.equal((await probe({status: 503})).state, 'unavailable');
    const success = await probe();
    assert.equal(success.state, 'ready');
    assert.equal(success.nodes.account, 'same');
    assert.equal(success.nodes.used_ratio, 0);
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
