# Third-party notices

Code in this repository that was adapted from other projects, with the
notice each licence asks to keep.

## ZernFlow

- Source: <https://github.com/zernio-dev/zernflow>, commit
  `e33ed4699b90b788fbebd8be38df437feebe2935`.
- Adapted into: `services/backend/src/glowlabs/domain/conversation_flow.py`
  and the matcher cases of `tests/backend/test_conversation_flow_domain.py`.
- From: `lib/flow-engine/types.ts` (flow shape), `lib/comment-processor.ts`
  (`matchCommentTrigger`), `lib/comment-processor.test.ts` (its cases),
  `lib/flow-engine/engine.ts` (`evaluateCondition`, `traverseNodes`).
- Rewritten in Python and modified; the changes are listed in the module's
  docstring. No package of that project is a dependency.

```
MIT License

Copyright (c) 2026 getlate-dev

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Consulted, nothing copied

- OpenReply, <https://github.com/diwennee/openreply>, commit
  `553bd17c48b1b58d145ad4091377ae1c38e4f320`, MIT. Read as a reference for
  the future direct Meta adapter (see `docs/conversations.md`).
