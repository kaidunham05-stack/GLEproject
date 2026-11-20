# Coding style guide

Use these guidelines when adding or editing code. Keep the structure easy to scan and explain intent through spacing, names, and focused modules. Preserve existing spacing when making style-only edits; do not run formatters that remove the spacing described here. Preserve behavior when making style-only changes.

## Whitespace and layout

- Keep function and method signatures on one physical line, including nested functions, even when a line is long. Put an empty line immediately after each signature, except when the first statement is a docstring. In that case, put the docstring immediately after the signature with no empty line between them.
- Keep control-flow headers on one physical line, including long loop headers.
- Put an empty line before each loop and after its header when the body begins on the next line.
- Use blank lines to separate setup, decisions, and resulting work into logical blocks.
- When an `if` has one body statement and no `else` or `elif`, put the statement on the same line as the condition. Put a blank line after a one-line guard before the next step.
- Always have an empty line before and after an `if`, an `elif`, and an `else`, even when it is a one-line guard.
- Put an empty line immediately after the body of every logical, loop, `try`/`except`/`finally`, and `with` block, including each branch or handler body.
- Separate `try` and `except` headers from surrounding code and from the first statement in each body with blank lines. Separate the completed exception-handling block from the next logical block.
- Always have an empty line before and after a `try`, an `except`, and a `finally` block, even when it is a one-line guard.
- Always have an empty line before and after a `with` statement, even when it is a one-line guard.
- Put a blank line before and after each `return` statement, even if a stand alone one. Keep a return on the same line as its condition when it is the only statement in an `if` body.
- Blank lines must be empty; do not leave spaces or tabs on them.

## Names and expressions

- Calculate values before placing them in a list, tuple, dictionary, or other literal when the calculation would obscure the structure. Give intermediate results descriptive names.
- Give meaningful arguments descriptive names before passing them to APIs, especially calculated coordinates, positions, colors, dimensions, and configuration values. Avoid burying calculations or unexplained values in function calls.
- Prefer names that describe a value's purpose over abbreviations or generic temporary names. Use uppercase names for module-level constants.
- Assign nontrivial logical results to descriptively named variables before using them in an `if`, especially negated API calls, waits, and compound checks. Name the variable for the state or reason being tested (for example, `class_registration_failed = not RegisterClassW(...)`, then `if class_registration_failed:`). Separate the assignment and `if` with a blank line.
- Keep expressions readable. Extract a calculation into a named variable when it makes the next operation easier to understand; comments may explain context that a name cannot convey.

## Classes and project structure

- Keep classes focused on one area of responsibility.
- Use small, cohesive classes and functions. Keep simple data records minimal; use a data class when it clearly represents a bundle of related values.
- Group imports in this order, with a blank line between groups: standard library, third-party packages, then project-local modules.

## Documentation and resource handling

- Add concise module and class docstrings that describe their purpose. Add function docstrings when they clarify the contract or behavior beyond what the name and signature communicate.
- Write every docstring across multiple lines, with the opening and closing triple quotes (`"""`) each on their own line.
- Use context managers or `try`/`finally` to make resource ownership and cleanup clear.
- Prefer comments that explain why a choice is necessary or provide non-obvious context. Avoid comments that merely restate the code.

## Editing

- Treat the existing code's spacing as intentional unless the task asks for a broader formatting change.
- Make style-only changes without changing behavior.


---

## Python-specific conventions

# Coding and project structure style

Use these guidelines when adding or editing code. Keep the structure easy to scan and explain intent through spacing, names, and focused modules. Preserve existing spacing when making style-only edits; do not run formatters that remove the spacing described here. Preserve behavior when making style-only changes.

## Whitespace and layout

- Keep function and method signatures on one physical line, including nested functions, even when a line is long. Put an empty line immediately after each signature.
- Keep control-flow headers on one physical line, including long loop headers.
- Put an empty line before each loop and after its header when the body begins on the next line.
- Use blank lines to separate setup, decisions, and resulting work into logical blocks.
- When an `if` has one body statement and no `else` or `elif`, put the statement on the same line as the condition.
- A blank line is required before and after an `if`, `elif`, `else`, `for`, `while`, `try`, `except`, `finally` or `with`.
- Separate the contents of a block of code associated with a control flow statement from the next code with a blank line.
- Put a blank line before each standalone `return`. Keep a return on the same line as its condition when it is the only statement in an `if` body.
- Blank lines must be empty; do not leave spaces or tabs on them.

## Names and expressions

- Calculate values before placing them in a list, tuple, dictionary, or other literal when the calculation would obscure the structure. Give intermediate results descriptive names.
- Give meaningful arguments descriptive names before passing them to APIs, especially calculated coordinates, positions, colors, dimensions, and configuration values. Avoid burying calculations or unexplained values in function calls.
- Prefer names that describe a value's purpose over abbreviations or generic temporary names. Use uppercase names for module-level constants.
- Keep expressions readable. Extract a calculation into a named variable when it makes the next operation easier to understand; comments may explain context that a name cannot convey.

## Modules and project structure

- Keep modules focused on one area of responsibility. Put reusable helpers and custom classes in a dedicated support or equivalent package rather than growing a single entry-point module.
- Keep top-level scripts and entry points focused on parsing inputs, connecting components, and starting the application. Move reusable behavior and state into focused modules.
- Use small, cohesive classes and functions. Keep simple data records minimal; use a data class when it clearly represents a bundle of related values.
- Group imports in this order, with a blank line between groups: standard library, third-party packages, then project-local modules.

## Documentation and resource handling

- Add concise module and class docstrings that describe their purpose. Add function docstrings when they clarify the contract or behavior beyond what the name and signature communicate.
- Use context managers or `try`/`finally` to make resource ownership and cleanup clear.
- Prefer comments that explain why a choice is necessary or provide non-obvious context. Avoid comments that merely restate the code.

## Editing

- Treat the existing code's spacing as intentional unless the task asks for a broader formatting change.
- Make style-only changes without changing behavior.


---

## JavaScript-specific conventions

# JavaScript coding style guide

Use these guidelines when adding or editing JavaScript. Make structure easy to scan and explain intent through spacing, names, and focused functions. Treat existing spacing as intentional during narrow edits. Do not run a formatter that removes the spacing described here. Preserve behavior during style-only changes.

## Whitespace and layout

- Keep function and method signatures on one physical line, including nested functions. Put an empty line immediately after the opening brace of a multiline function or method. Short, one-line arrow callbacks may stay inline.
- Keep `if`, `else if`, `for`, `while`, `switch`, `try`, and `catch` headers on one physical line. Keep `else` and `catch` attached to the preceding closing brace in JavaScript's usual `} else {` and `} catch (...) {` form.
- Put an empty line before each loop and after its opening brace when its body spans multiple lines.
- Use blank lines to separate setup, decisions, and resulting work into logical blocks. Leave an empty line after a completed multiline control-flow block when another step follows.
- Use one-line guards for a single `return`, `throw`, or similarly clear action when there is no `else`. Leave a blank line after a one-line guard before the next step.
- Separate the body of each multiline `if`, `else if`, `else`, `try`, `catch`, and `finally` branch from its header with an empty line. Do not force a blank line between `}` and its attached `else` or `catch`.
- Separate a `return` from preceding unrelated work with a blank line. A blank line is unnecessary between `return` and a closing brace.
- Blank lines must be empty; do not leave spaces or tabs on them.

## Names and expressions

- Calculate values before placing them in arrays, objects, or API calls when the calculation would obscure the structure. Give intermediate results descriptive names.
- Give calculated coordinates, positions, colors, dimensions, and configuration values meaningful names before passing them to APIs.
- Prefer names that describe a value's purpose over abbreviations or generic temporary names. Use uppercase names for fixed module-level configuration constants; keep mutable module state and runtime objects in camelCase.
- Assign nontrivial logical results to descriptive variables before using them in an `if`, especially negated API calls and compound checks. Separate the assignment and `if` with a blank line.
- Extract a calculation when it makes the next operation easier to understand. Comments may explain context that a name cannot convey.

## Functions, classes, and modules

- Keep classes and functions focused on one responsibility. Use small helpers when they make a larger workflow easier to follow, without splitting simple code solely to shorten it.
- Keep simple data records as plain objects. Introduce a class only when behavior or lifecycle belongs with the data.
- Group imports in this order, with a blank line between groups: platform or built-in modules, third-party packages, then project-local modules.
- Use semicolons consistently. Use `const` by default and `let` when a binding must be reassigned.

## Documentation and resource handling

- Add a concise file-level comment or JSDoc block describing a module's purpose when the filename and exports do not make it clear. Add JSDoc to public classes and functions when it clarifies their contract. Avoid comments that merely restate the code.
- Write multiline JSDoc with `/**` and `*/` on their own lines. Use `@param`, `@returns`, and `@throws` when they convey useful behavior or constraints.
- Make ownership and cleanup of listeners, timers, and other resources clear. Use `AbortController`, `try`/`finally`, or an explicit disposal method as appropriate.
- Prefer comments that explain why a choice is necessary or provide non-obvious context.

## Editing

- Preserve behavior when making style-only changes. Change names, spacing, and structure deliberately, and verify syntax plus any relevant behavior afterward.
