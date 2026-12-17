"""Starter question pack: 11 categories x 3 questions. Reference answers chhote study notes hain
(official nahi). User import ke baad unhe edit kar sakta hai."""


def _q(category, difficulty, text, explanation):
    return {"category": category, "difficulty": difficulty, "text": text, "explanation": explanation}


STARTER_QUESTIONS = [
    # ---- Python
    _q("python", "easy", "What is the difference between a list and a tuple in Python?",
       "Lists are mutable (you can add, remove or change items); tuples are immutable. A tuple is hashable when "
       "all its items are hashable, so it can be a dictionary key or set member; a list cannot. Tuples signal "
       "fixed data and are slightly lighter."),
    _q("python", "medium", "What are decorators in Python and how do they work?",
       "A decorator is a callable that takes a function and returns a new function, usually wrapping the original "
       "to add behaviour such as logging, caching or access checks. The @decorator syntax is shorthand for "
       "func = decorator(func). Use functools.wraps to keep the original name and docstring."),
    _q("python", "hard", "What is the GIL and how does it affect multithreading?",
       "The Global Interpreter Lock in CPython allows only one thread to execute Python bytecode at a time, so "
       "CPU-bound threads do not run in parallel. I/O-bound threads still benefit because the lock is released "
       "while waiting. For CPU-bound work use multiprocessing or native extensions that release the GIL "
       "(CPython 3.13 also has an experimental free-threaded build)."),
    # ---- Django
    _q("django", "easy", "Explain Django's MVT architecture.",
       "Model defines the data and talks to the database through the ORM; View holds the request-handling logic "
       "and returns a response; Template renders the HTML. The URL dispatcher maps a URL to a view, which loads "
       "data from models and passes it to a template."),
    _q("django", "medium", "What is the difference between select_related and prefetch_related?",
       "select_related follows ForeignKey/OneToOne relations with a SQL JOIN and fetches everything in one query. "
       "prefetch_related runs a separate query for the related objects and joins them in Python, so it also works "
       "for ManyToMany and reverse foreign keys. Both help avoid the N+1 query problem."),
    _q("django", "medium", "How does Django's CSRF protection work?",
       "Django sets a CSRF token cookie and requires a matching token (the {% csrf_token %} form field or the "
       "X-CSRFToken header) on unsafe requests such as POST. CsrfViewMiddleware rejects requests whose token is "
       "missing or wrong, so another site cannot forge a request using your logged-in session."),
    # ---- SQL
    _q("sql", "easy", "What is the difference between INNER JOIN and LEFT JOIN?",
       "INNER JOIN returns only rows that have a match in both tables. LEFT JOIN returns all rows from the left "
       "table plus matching rows from the right table; where there is no match, the right-side columns are NULL."),
    _q("sql", "medium", "What is the difference between WHERE and HAVING?",
       "WHERE filters individual rows before grouping. HAVING filters groups after GROUP BY, so it can use "
       "aggregate functions such as COUNT or SUM."),
    _q("sql", "medium", "How does an index speed up queries, and what is its cost?",
       "An index (usually a B-tree) lets the database find rows without scanning the whole table, which speeds up "
       "filters, joins and sorting on the indexed columns. The cost is extra storage and slower INSERT, UPDATE and "
       "DELETE because the index must be maintained."),
    # ---- Java
    _q("java", "easy", "What is the difference between JDK, JRE and JVM?",
       "The JVM runs Java bytecode. The JRE is the JVM plus the standard class libraries needed to run programs. "
       "The JDK is the JRE plus development tools such as the compiler (javac). Modern distributions ship only "
       "the JDK."),
    _q("java", "medium", "What is the difference between an abstract class and an interface?",
       "An abstract class can hold state (fields), constructors, and both abstract and concrete methods, and a "
       "class can extend only one. An interface defines a contract (with default and static methods since Java 8) "
       "and a class can implement many. Use an interface for capabilities and an abstract class for shared base "
       "state and behaviour."),
    _q("java", "medium", "How does HashMap work internally?",
       "HashMap stores entries in an array of buckets. The key's hashCode() selects the bucket and equals() finds "
       "the exact key. Collisions are chained in a linked list that becomes a balanced tree when a bucket grows "
       "large (Java 8+). The table resizes when the load factor (0.75 by default) is exceeded."),
    # ---- Data Structures & Algorithms
    _q("dsa", "easy", "What is the difference between an array and a linked list?",
       "Arrays use contiguous memory with O(1) access by index but O(n) insertion or deletion in the middle. "
       "Linked lists store nodes connected by pointers: O(1) insertion or deletion when you already hold the node, "
       "but O(n) access by position."),
    _q("dsa", "medium", "What is the time complexity of binary search and what does it require?",
       "O(log n). The data must be sorted (or otherwise monotonic) and support random access; each step halves the "
       "search space."),
    _q("dsa", "medium", "Explain BFS versus DFS and when to use each.",
       "BFS explores level by level using a queue and finds the shortest path in an unweighted graph. DFS goes as "
       "deep as possible first using a stack or recursion and suits cycle detection, topological sorting and "
       "exploring all paths. Both run in O(V + E)."),
    # ---- HTML
    _q("html", "easy", "What is semantic HTML and why does it matter?",
       "Semantic elements such as header, nav, main, article and footer describe the meaning of content, not just "
       "its looks. They improve accessibility (screen readers), SEO and code readability."),
    _q("html", "easy", "What is the difference between <div> and <span>?",
       "div is a block-level container that starts on a new line and takes the full width. span is an inline "
       "container used to wrap part of the text without breaking the line."),
    _q("html", "medium", "What is the difference between localStorage, sessionStorage and cookies?",
       "localStorage persists until it is cleared; sessionStorage lasts for the browser tab session. Both stay on "
       "the client and typically allow about 5 MB. Cookies are small (about 4 KB), can have an expiry, and are "
       "sent to the server with every request, which suits sessions but adds overhead."),
    # ---- CSS
    _q("css", "easy", "Explain the CSS box model.",
       "Every element is a box made of content, padding, border and margin (inside to outside). With "
       "box-sizing: border-box the width and height include padding and border; with content-box they cover only "
       "the content."),
    _q("css", "medium", "How does CSS specificity work?",
       "When rules conflict, the more specific selector wins: inline styles beat IDs, which beat classes, "
       "attributes and pseudo-classes, which beat element selectors. If specificity is equal, the later rule wins. "
       "!important overrides normal rules and should be used sparingly."),
    _q("css", "medium", "What is the difference between Flexbox and Grid?",
       "Flexbox lays items out in one dimension (a row or a column) and is great for components and alignment. "
       "Grid is two-dimensional (rows and columns together) and suits page or card layouts. They are often "
       "combined."),
    # ---- JavaScript
    _q("javascript", "easy", "What is the difference between var, let and const?",
       "var is function-scoped and hoisted (initialized as undefined). let and const are block-scoped and sit in "
       "the temporal dead zone until declared. const prevents reassigning the binding, but an object it points to "
       "can still be mutated."),
    _q("javascript", "medium", "What is a closure in JavaScript?",
       "A closure is a function that remembers the variables of the scope in which it was created, even after "
       "that scope has finished running. It is used for data privacy, factory functions and callbacks."),
    _q("javascript", "medium", "Explain the event loop, promises and async/await.",
       "JavaScript runs on a single thread. The event loop takes tasks from queues when the call stack is empty, "
       "running microtasks (promise callbacks) before the next macrotask (timers, I/O). A promise represents a "
       "future value; async/await lets you write promise-based code in a sequential style."),
    # ---- React
    _q("react", "easy", "What is the virtual DOM?",
       "React keeps a lightweight in-memory representation of the UI. When state changes it builds a new tree, "
       "compares it with the previous one (reconciliation) and applies only the necessary changes to the real "
       "DOM."),
    _q("react", "medium", "What is the difference between props and state?",
       "Props are inputs passed from a parent and are read-only inside the component. State is data owned and "
       "updated by the component itself (for example with useState); changing it triggers a re-render."),
    _q("react", "medium", "How does the useEffect hook work and what is the dependency array?",
       "useEffect runs side effects (fetching, subscriptions, timers) after render. The dependency array controls "
       "when it re-runs: an empty array runs once after mount, listed values re-run it when they change, and no "
       "array runs it after every render. A returned function cleans up before the next run or on unmount."),
    # ---- Machine Learning
    _q("machine_learning", "easy", "What is the difference between supervised and unsupervised learning?",
       "Supervised learning trains on labelled data to predict a target (classification, regression). "
       "Unsupervised learning finds structure in unlabelled data (clustering, dimensionality reduction)."),
    _q("machine_learning", "medium", "What are overfitting and underfitting, and how do you handle them?",
       "Overfitting: the model memorizes the training data and performs poorly on new data (high variance). "
       "Underfitting: the model is too simple to capture the pattern (high bias). Reduce overfitting with more "
       "data, regularization, simpler models, dropout or early stopping; reduce underfitting with better features "
       "or a more flexible model."),
    _q("machine_learning", "medium", "Explain precision, recall and F1-score.",
       "Precision = TP / (TP + FP): of the predicted positives, how many are correct. Recall = TP / (TP + FN): of "
       "the real positives, how many were found. F1 is their harmonic mean, useful with imbalanced classes when "
       "you need a balance of both."),
    # ---- HR
    _q("hr", "easy", "Tell me about yourself.",
       "Give a short, structured pitch (1-2 minutes): present (your current role or studies and strengths), past "
       "(relevant experience or projects), future (why this role). Keep it relevant to the job, not your life "
       "story."),
    _q("hr", "medium", "What is your greatest weakness?",
       "Pick a real, non-critical weakness, show self-awareness and explain the concrete steps you are taking to "
       "improve, ideally with a small example of progress. Avoid clichés such as 'I work too hard'."),
    _q("hr", "medium", "Describe a time you faced a conflict or a failure and what you learned.",
       "Use the STAR method: Situation, Task, Action, Result. Be honest, focus on your own actions, and end with "
       "the lesson and how you apply it now."),
]