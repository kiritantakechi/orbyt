// ESLint configuration for the LuCI apps and theme: ESLint's recommended rule
// set, matching upstream LuCI, with every rule enforced as an error. Keep this
// configuration self-contained with zero imports so the quality environment runs
// it directly.

// LuCI evaluates each view or class in strict mode inside a function wrapper
// receiving window, document, L, and the modules declared by leading
// 'require <class> [as <name>]' directives (compileClass() in luci-base's
// luci.js). The processor below lints each file inside that exact wrapper,
// matching upstream LuCI's eslint-plugin-luci.mjs.
const requireDirective = /^require[ \t]+(\S+)(?:[ \t]+as[ \t]+([a-zA-Z_]\S*))?$/;
const strictDirective = /^use[ \t]+strict$/;

// requiredNames(source): the names of the file's require directives, read as
// luci.js reads them: comments skipped, the quoted strings up to the first
// that is neither a require nor 'use strict'.
function requiredNames(source) {
	const names = [];

	for (let i = 0, off = -1, prev = -1, quote = -1, comment = -1, esc = false; i < source.length; i++) {
		const chr = source.charCodeAt(i);

		if (esc) {
			esc = false;
		}
		else if (comment != -1) {
			if ((comment == 47 && chr == 10) || (comment == 42 && prev == 42 && chr == 47))
				comment = -1;
		}
		else if ((chr == 42 || chr == 47) && prev == 47) {
			comment = chr;
		}
		else if (chr == 92) {
			esc = true;
		}
		else if (chr == quote) {
			const directive = source.substring(off, i);
			const match = requireDirective.exec(directive);

			if (match)
				names.push(match[2] || match[1].replace(/[^a-zA-Z0-9_]/g, '_'));
			else if (!strictDirective.exec(directive))
				break;

			off = -1;
			quote = -1;
		}
		else if (quote == -1 && (chr == 34 || chr == 39)) {
			off = i + 1;
			quote = chr;
		}

		prev = chr;
	}

	return names;
}

// The wrapper's length per file, which postprocess() takes off line 1.
const prefixes = new Map();

const luci = {
	meta: { name: 'orbyt-luci' },
	processors: {
		require: {
			meta: { name: 'orbyt-luci/require' },
			preprocess(text, filename) {
				const names = requiredNames(text);

				if (!names.length) {
					prefixes.delete(filename);
					return [text];
				}

				const prefix = `'use strict'; (function(window, document, L, ${names.join(', ')}) {`;

				prefixes.set(filename, prefix.length);

				return [`${prefix}${text} })`];
			},
			// A message about the wrapper itself goes, but a parse error there
			// (a name required twice, which luci.js refuses too) stays.
			postprocess(messages, filename) {
				const shift = prefixes.get(filename) || 0;

				prefixes.delete(filename);

				if (!shift)
					return messages.flat();

				const inWrapper = (message) => message.line == 1 && message.column <= shift;

				return messages.flat().filter((message) => message.fatal || !inWrapper(message)).map((message) => inWrapper(message) ? {
					...message, column: 1, endLine: undefined, endColumn: undefined,
				} : {
					...message,
					column: message.line == 1 ? message.column - shift : message.column,
					endColumn: (message.endLine == 1 && message.endColumn) ? message.endColumn - shift : message.endColumn,
				});
			},
		},
	},
};

// ESLint 10's recommended set (@eslint/js 10.0.1), named here because the
// configuration imports nothing.
const recommended = [
	'constructor-super', 'for-direction', 'getter-return', 'no-async-promise-executor',
	'no-case-declarations', 'no-class-assign', 'no-compare-neg-zero', 'no-cond-assign',
	'no-const-assign', 'no-constant-binary-expression', 'no-constant-condition',
	'no-control-regex', 'no-debugger', 'no-delete-var', 'no-dupe-args', 'no-dupe-class-members',
	'no-dupe-else-if', 'no-dupe-keys', 'no-duplicate-case', 'no-empty', 'no-empty-character-class',
	'no-empty-pattern', 'no-empty-static-block', 'no-ex-assign', 'no-extra-boolean-cast',
	'no-fallthrough', 'no-func-assign', 'no-global-assign', 'no-import-assign',
	'no-invalid-regexp', 'no-irregular-whitespace', 'no-loss-of-precision',
	'no-misleading-character-class', 'no-new-native-nonconstructor', 'no-nonoctal-decimal-escape',
	'no-obj-calls', 'no-octal', 'no-prototype-builtins', 'no-redeclare', 'no-regex-spaces',
	'no-self-assign', 'no-setter-return', 'no-shadow-restricted-names', 'no-sparse-arrays',
	'no-this-before-super', 'no-unassigned-vars', 'no-undef', 'no-unexpected-multiline',
	'no-unreachable', 'no-unsafe-finally', 'no-unsafe-negation', 'no-unsafe-optional-chaining',
	'no-unused-labels', 'no-unused-private-class-members', 'no-unused-vars',
	'no-useless-assignment', 'no-useless-backreference', 'no-useless-catch', 'no-useless-escape',
	'no-with', 'preserve-caught-error', 'require-yield', 'use-isnan', 'valid-typeof',
];

export default [
	{
		files: ['**/*.js'],
		plugins: { luci },
		processor: 'luci/require',
		linterOptions: {
			reportUnusedDisableDirectives: 'error',
		},
		languageOptions: {
			sourceType: 'script',
			ecmaVersion: 2026,
			parserOptions: {
				ecmaFeatures: { globalReturn: true },
			},
			globals: {
				// LuCI's runtime: translation, the L object, the element builder.
				_: 'readonly',
				N_: 'readonly',
				L: 'readonly',
				E: 'readonly',
				// The browser's, as the pages use them.
				window: 'readonly',
				document: 'readonly',
			},
		},
		rules: {
			...Object.fromEntries(recommended.map((rule) => [rule, 'error'])),
			// gettext's scanner wants a slash in a regular expression escaped,
			// also inside a character class (as LuCI's configuration says).
			'no-useless-escape': ['error', { allowRegexCharacters: ['/'] }],
		},
	},
];
