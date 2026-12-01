/* Test-only native epoch probe. Not a supported extension API or a fix. */
#define Py_BUILD_CORE
#define Py_BUILD_CORE_MODULE
#include "Python.h"
#include "pycore_tstate.h"
#include "pycore_qsbr.h"

#ifndef Py_GIL_DISABLED
#  error "This probe requires the pinned free-threaded CPython build"
#endif

static PyObject *
probe(PyObject *Py_UNUSED(module), PyObject *args)
{
    PyObject *sequence;
    int operation;
    if (!PyArg_ParseTuple(args, "Oi", &sequence, &operation)) {
        return NULL;
    }
    if ((!PyList_CheckExact(sequence) && !PyTuple_CheckExact(sequence)) ||
        operation < 0 || operation > 2) {
        PyErr_SetString(PyExc_ValueError, "Requires an exact list/tuple and operation 0..2");
        return NULL;
    }
    PyObject *method = NULL;
    if (operation != 0) {
        method = PyObject_GetAttrString(sequence, operation == 1 ? "index" : "count");
        if (method == NULL) {
            return NULL;
        }
    }
    PyObject *start = PyLong_FromLong(1);
    if (start == NULL) {
        Py_XDECREF(method);
        return NULL;
    }
    _PyThreadStateImpl *tstate = (_PyThreadStateImpl *)PyThreadState_Get();
    /* Same atomic operation as _Py_qsbr_advance() in the pinned runtime.
     * Use the inline operation because that internal function is not an
     * exported extension API. All call arguments were prepared above. */
    uint64_t goal = _Py_atomic_add_uint64(&tstate->qsbr->shared->wr_seq,
                                         QSBR_INCR) + QSBR_INCR;
    PyObject *result;
    uint64_t observed;
    if (operation == 0) {
        int found = Py_TYPE(sequence)->tp_as_sequence->sq_contains(sequence, Py_False);
        observed = _Py_atomic_load_uint64_acquire(&tstate->qsbr->seq);
        result = found < 0 ? NULL : PyBool_FromLong(found);
    }
    else if (operation == 1) {
        PyObject *call_args[] = {Py_False, start};
        result = PyObject_Vectorcall(method, call_args, 2, NULL);
        observed = _Py_atomic_load_uint64_acquire(&tstate->qsbr->seq);
    }
    else {
        result = PyObject_CallOneArg(method, Py_False);
        observed = _Py_atomic_load_uint64_acquire(&tstate->qsbr->seq);
    }
    Py_DECREF(start);
    Py_XDECREF(method);
    if (result == NULL) {
        return NULL;
    }
    PyObject *answer = Py_BuildValue("KKO", (unsigned long long)goal,
                                   (unsigned long long)observed, result);
    Py_DECREF(result);
    return answer;
}

static PyMethodDef methods[] = {
    {"probe", probe, METH_VARARGS, "Observe QSBR progress within a native sequence scan."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "_qsbr_probe", NULL, -1, methods
};

PyMODINIT_FUNC
PyInit__qsbr_probe(void)
{
    PyObject *m = PyModule_Create(&module);
    if (m != NULL) {
        PyUnstable_Module_SetGIL(m, Py_MOD_GIL_NOT_USED);
    }
    return m;
}
