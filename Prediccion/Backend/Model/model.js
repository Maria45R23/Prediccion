import { Schema, model } from 'mongoose';

const Esqueleto = new Schema({

    Nombre: String,
    Matricula: Number,
    Carrera: String,

    Materias: {

        VisionPorComputadora: {
            Parcial1: Number,
            Parcial2: Number,
            Parcial3: Number,
            Promedio: Number
        },

        MachineLearning: {
            Parcial1: Number,
            Parcial2: Number,
            Parcial3: Number,
            Promedio: Number
        },

        Ingles: {
            Parcial1: Number,
            Parcial2: Number,
            Parcial3: Number,
            Promedio: Number
        },

        MineriaDeDatos: {
            Parcial1: Number,
            Parcial2: Number,
            Parcial3: Number,
            Promedio: Number
        },

        ProyectoIntegrador: {
            Parcial1: Number,
            Parcial2: Number,
            Parcial3: Number,
            Promedio: Number
        }
    },

    PromedioGeneral: Number,
    Media: Number,
    Rango: Number,
    Status: Boolean

});

export const Tabla = model("Tabla de alumnos", Esqueleto);